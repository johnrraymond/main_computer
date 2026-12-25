#!/usr/bin/env python3
"""Backend MCEL dev-loop claim ledger.

This runner is the first backend-only step toward cutting the user out of the
MCEL dev-test cycle.  It checks the environment, the authored package, and
diagnostic-plugin visibility, then runs one deterministic Calculator
mode-switch scenario in headless Chromium when Playwright is available.

The output is a claim ledger, not a certification.  Missing Playwright or
Chromium is reported as SMOKE, named claim failures are FAIL, and a passing
scenario still does not by itself prove ``semantic-runtime-proven`` status.
Progress logs go to stderr with ``where=`` paths; ``--json`` keeps stdout as
pure JSON.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

try:
    from .mcel_application_packages import build_application_package_catalog, repository_root
    from .mcel_node_runtime import resolve_node_executable
except ImportError:  # pragma: no cover - direct script execution fallback
    _ROOT = Path(__file__).resolve().parents[1]
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from main_computer.mcel_application_packages import build_application_package_catalog, repository_root
    from main_computer.mcel_node_runtime import resolve_node_executable


RUNNER_VERSION = "mcel-dev-loop-v4"
REPORT_SCHEMA = "mcel.dev-loop-report.v1"
SUPPORTED_SCENARIOS = {
    ("calculator", "mode-switch"),
    ("document", "open-scratchpad"),
    ("document", "open-document"),
    ("document", "list-documents"),
    ("onlyoffice", "refresh-workbooks"),
    ("web-studio", "list-sites"),
    ("email", "inventory"),
    ("slh", "refresh-identities"),
    ("email", "load-mailbox"),
    ("wallet", "background-summary"),
    ("revision-control", "load-projects"),
    ("wallet", "background-refresh"),
    ("wallet", "portfolio-preview"),
    ("wallet", "organization-wallets"),
    ("wallet", "background-pending"),
    ("wallet", "background-network-health"),
    ("web-studio", "publish-site"),
    ("web-studio", "discard-draft"),
    ("web-studio", "close-preview"),
    ("web-studio", "stage-ai"),
    ("web-studio", "propose-ai"),
    ("web-studio", "plan-publishing"),
    ("web-studio", "inspect-publishing"),
    ("web-studio", "inspect-runtime"),
    ("web-studio", "open-preview"),
    ("web-studio", "archive-site"),
    ("web-studio", "save-file"),
    ("web-studio", "open-file"),
    ("web-studio", "open-site"),
    ("web-studio", "create-site"),
    ("onlyoffice", "refresh-server-status"),
    ("onlyoffice", "import-file"),
    ("onlyoffice", "import-chat-variables"),
    ("onlyoffice", "create-workbook"),
    ("document", "editor-revision-copy"),
    ("document", "editor-revision-checkpoint"),
    ("document", "editor-revision-history"),
    ("document", "lock-selection"),
    ("document", "new-document"),
    ("document", "export-pdf"),
    ("document", "export-epub"),
    ("document", "apply-ai-proposal"),
    ("document", "request-ai-proposal"),
    ("document", "lock-document"),
    ("document", "save-candidate-draft"),
    ("code-editor", "list-files"),
    ("file-explorer", "load-roots"),
    ("task-manager", "refresh"),
    ("code-editor", "open-source"),
    ("code-editor", "save-source"),
    ("code-editor", "studio-repair-packet"),
    ("code-editor", "studio-regression-run"),
    ("code-editor", "studio-proof-export"),
    ("code-editor", "studio-proof-inspect"),
    ("code-editor", "studio-proof-list"),
    ("code-editor", "studio-runtime-replay"),
    ("code-editor", "studio-runtime-evidence"),
    ("code-editor", "studio-runtime-route-leave"),
    ("code-editor", "studio-runtime-commit"),
    ("code-editor", "studio-runtime-stage"),
    ("code-editor", "studio-runtime-route-enter"),
    ("code-editor", "studio-runtime-repair"),
    ("code-editor", "studio-runtime-serialize"),
    ("code-editor", "studio-runtime-validate"),
    ("code-editor", "studio-runtime-mount"),
    ("code-editor", "preview-studio-serialization"),
    ("code-editor", "check-studio-draft"),
    ("code-editor", "inspect-scm-route-contract"),
    ("code-editor", "inspect-scm-component-contract"),
    ("code-editor", "run-component-doc-script"),
    ("code-editor", "read-component-doc-viewport-config"),
    ("code-editor", "read-component-doc"),
    ("code-editor", "list-component-docs"),
    ("code-editor", "apply-reviewed-change"),
    ("code-editor", "prepare-reviewed-change"),
    ("code-editor", "preview-aider-plan"),
    ("code-editor", "load-aider-archive"),
    ("code-editor", "reset-aider-context"),
    ("code-editor", "archive-aider-context"),
    ("code-editor", "run-aider"),
    ("code-editor", "aider-jobs"),
    ("code-editor", "aider-context"),
    ("code-editor", "browse-directory"),
    ("file-explorer", "preview-entry"),
    ("file-explorer", "browse"),
    ("file-explorer", "search"),
    ("file-explorer", "open-repository"),
    ("file-explorer", "open-with"),
    ("file-explorer", "enter-directory"),
    ("task-manager", "query-refresh"),
    ("task-manager", "task-ai"),
    ("task-manager", "run-schedule"),
    ("task-manager", "delete-schedule"),
    ("task-manager", "create-schedule"),
    ("task-manager", "shutdown-server"),
    ("task-manager", "restart-server"),
    ("task-manager", "start-server"),
    ("task-manager", "kill-process"),
    ("task-manager", "terminate-process"),
    ("task-manager", "server-status"),
    ("task-manager", "list-schedules"),
    ("task-manager", "refresh-hardware"),
    ("task-manager", "refresh-connections"),
    ("task-manager", "refresh-all"),
    ("pantry", "list-items"),
    ("pantry", "shopping-list"),
    ("pantry", "expiring-items"),
    ("pantry", "add-item"),
    ("pantry", "adjust-quantity"),
    ("pantry", "update-settings"),
    ("byzantine-scheduler", "list-chats"),
    ("byzantine-scheduler", "list-obligations"),
    ("byzantine-scheduler", "list-findings"),
    ("byzantine-scheduler", "list-remedies"),
    ("byzantine-scheduler", "mark-questionable"),
    ("byzantine-scheduler", "regenerate-work"),
    ("byzantine-scheduler", "update-policy"),
    ("byzantine-scheduler", "validate-work"),
    ("byzantine-scheduler", "grant-consent"),
}
SEMANTIC_SCENARIOS = {
    ("onlyoffice", "refresh-server-status"): {
        "hostKind": "onlyoffice", "intentId": "intent:refresh-server-status",
        "endpoint": "/api/applications/onlyoffice/status", "readyText": "ONLYOFFICE ready",
        "surfaceText": "private-workbook.xlsx", "intentClass": "manual",
        "manualAction": "onlyoffice-refresh-server-status",
    },
    ("onlyoffice", "import-file"): {
        "hostKind": "onlyoffice", "intentId": "intent:import-file",
        "endpoint": "/api/applications/onlyoffice/import-file", "readyText": "ONLYOFFICE ready",
        "surfaceText": "private-workbook.xlsx", "intentClass": "manual",
        "manualAction": "onlyoffice-import-file",
    },
    ("onlyoffice", "import-chat-variables"): {
        "hostKind": "onlyoffice", "intentId": "intent:import-chat-variables",
        "endpoint": "/api/applications/onlyoffice/import-chat-variables", "readyText": "ONLYOFFICE ready",
        "surfaceText": "Chat variables", "intentClass": "manual",
        "manualAction": "onlyoffice-import-chat-variables",
    },
    ("slh", "refresh-identities"): {
        "hostKind": "slh", "intentId": "intent:refresh-identities",
        "endpoint": "/api/applications/slh/identities", "readyText": "SLH",
        "surfaceText": "private-identity", "intentClass": "activation",
    },
    ("email", "load-mailbox"): {
        "hostKind": "email", "intentId": "intent:load-mailbox",
        "endpoint": "/api/applications/email", "readyText": "Connected",
        "surfaceText": "private-subject", "intentClass": "manual",
        "activationIntentId": "intent:inventory", "manualAction": "email-load-mailbox",
    },
    ("email", "inventory"): {
        "hostKind": "email", "intentId": "intent:inventory",
        "endpoint": "/api/applications/email", "readyText": "Connected",
        "surfaceText": "private@example.com", "intentClass": "activation",
    },
    ("revision-control", "load-projects"): {
        "hostKind": "revision-control", "intentId": "intent:load-projects",
        "endpoint": "/api/revision/projects", "readyText": "Revision",
        "surfaceText": "private-project-name", "intentClass": "activation",
    },
    ("wallet", "portfolio-preview"): {
        "hostKind": "wallet", "intentId": "intent:portfolio-preview",
        "endpoint": "/api/applications/wallet/backend", "readyText": "portfolio",
        "surfaceText": "credits", "intentClass": "activation",
    },
    ("wallet", "background-refresh"): {
        "hostKind": "wallet", "intentId": "intent:background-refresh",
        "endpoint": "/api/applications/wallet/backend", "readyText": "portfolio",
        "surfaceText": "credits", "intentClass": "activation",
    },
    ("wallet", "background-pending"): {
        "hostKind": "wallet", "intentId": "intent:background-pending",
        "endpoint": "/api/applications/wallet/backend", "readyText": "portfolio",
        "surfaceText": "credits", "intentClass": "activation",
    },
    ("wallet", "organization-wallets"): {
        "hostKind": "wallet", "intentId": "intent:organization-wallets",
        "endpoint": "/api/applications/wallet/backend", "readyText": "portfolio",
        "surfaceText": "credits", "intentClass": "activation",
    },
    ("wallet", "background-network-health"): {
        "hostKind": "wallet", "intentId": "intent:background-network-health",
        "endpoint": "/api/applications/wallet/backend", "readyText": "portfolio",
        "surfaceText": "credits", "intentClass": "activation",
    },
    ("wallet", "background-summary"): {
        "hostKind": "wallet", "intentId": "intent:background-summary",
        "endpoint": "/api/applications/wallet/backend", "readyText": "portfolio",
        "surfaceText": "credits", "intentClass": "activation",
    },
    ("web-studio", "publish-site"): {
        "hostKind": "web-studio", "intentId": "intent:publish-site",
        "endpoint": "/api/applications/web-studio/projects/publishing", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-publish-site",
    },
    ("web-studio", "close-preview"): {
        "hostKind": "web-studio", "intentId": "intent:close-preview",
        "endpoint": "/api/applications/web-studio/projects/preview", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-close-preview",
    },
    ("web-studio", "discard-draft"): {
        "hostKind": "web-studio", "intentId": "intent:discard-draft",
        "endpoint": "/api/applications/web-studio/projects/open", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-discard-draft",
    },
    ("web-studio", "propose-ai"): {
        "hostKind": "web-studio", "intentId": "intent:propose-ai",
        "endpoint": "/api/applications/web-studio/projects/ai/propose", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-propose-ai",
    },
    ("web-studio", "stage-ai"): {
        "hostKind": "web-studio", "intentId": "intent:stage-ai",
        "endpoint": "/api/applications/web-studio/projects/ai/propose", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-stage-ai",
    },
    ("web-studio", "inspect-publishing"): {
        "hostKind": "web-studio", "intentId": "intent:inspect-publishing",
        "endpoint": "/api/applications/web-studio/projects/publishing", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-inspect-publishing",
    },
    ("web-studio", "plan-publishing"): {
        "hostKind": "web-studio", "intentId": "intent:plan-publishing",
        "endpoint": "/api/applications/web-studio/projects/publishing", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-plan-publishing",
    },
    ("web-studio", "open-preview"): {
        "hostKind": "web-studio", "intentId": "intent:open-preview",
        "endpoint": "/api/applications/web-studio/projects/preview", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-open-preview",
    },
    ("web-studio", "inspect-runtime"): {
        "hostKind": "web-studio", "intentId": "intent:inspect-runtime",
        "endpoint": "/api/applications/web-studio/projects/runtime", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-inspect-runtime",
    },
    ("web-studio", "open-file"): {
        "hostKind": "web-studio", "intentId": "intent:open-file",
        "endpoint": "/api/applications/web-studio/projects/open", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-open-file",
    },
    ("web-studio", "save-file"): {
        "hostKind": "web-studio", "intentId": "intent:save-file",
        "endpoint": "/api/applications/web-studio/projects/save", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-save-file",
    },
    ("web-studio", "archive-site"): {
        "hostKind": "web-studio", "intentId": "intent:archive-site",
        "endpoint": "/api/applications/web-studio/projects/archive", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-archive-site",
    },
    ("web-studio", "create-site"): {
        "hostKind": "web-studio", "intentId": "intent:create-site",
        "endpoint": "/api/applications/web-studio/projects/create", "readyText": "",
        "surfaceText": "Created created-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-create-site",
    },
    ("web-studio", "open-site"): {
        "hostKind": "web-studio", "intentId": "intent:open-site",
        "endpoint": "/api/applications/web-studio/projects/open", "readyText": "",
        "surfaceText": "private-site", "intentClass": "manual",
        "activationIntentId": "intent:list-sites",
        "manualAction": "web-studio-open-site",
    },
    ("web-studio", "list-sites"): {
        "hostKind": "web-studio", "intentId": "intent:list-sites",
        "endpoint": "/api/applications/web-studio/projects", "readyText": "",
        "surfaceText": "private-site-name", "intentClass": "activation",
    },
    ("onlyoffice", "create-workbook"): {
        "hostKind": "onlyoffice", "intentId": "intent:create-workbook",
        "endpoint": "/api/applications/onlyoffice/create", "readyText": "ONLYOFFICE ready",
        "surfaceText": "private-workbook.xlsx", "intentClass": "manual",
        "manualAction": "onlyoffice-create-workbook",
    },
    ("onlyoffice", "refresh-workbooks"): {
        "hostKind": "onlyoffice", "intentId": "intent:refresh-workbooks",
        "endpoint": "/api/applications/onlyoffice/files", "readyText": "ONLYOFFICE ready",
        "surfaceText": "private-workbook.xlsx", "intentClass": "manual",
        "manualAction": "onlyoffice-refresh-workbooks",
    },
    ("document", "new-document"): {
        "hostKind": "document", "intentId": "intent:new-document",
        "endpoint": "/api/applications/docs/candidate-draft/write", "readyText": "Document Editor ready",
        "surfaceText": "New document created", "intentClass": "manual",
        "manualAction": "document-new-document",
    },
    ("document", "lock-selection"): {
        "hostKind": "document", "intentId": "intent:lock-selection",
        "endpoint": "/api/applications/docs/candidate-draft/read", "readyText": "Document Editor ready",
        "surfaceText": "Locked: private-document-title", "intentClass": "manual",
        "manualAction": "document-lock-selection",
    },
    ("document", "editor-revision-history"): {
        "hostKind": "document", "intentId": "intent:editor-revision-history",
        "endpoint": "/api/revision/editor-revisions", "readyText": "Document Editor ready",
        "surfaceText": "private-revision-group", "intentClass": "manual",
        "manualAction": "document-editor-revision-history",
    },
    ("document", "editor-revision-checkpoint"): {
        "hostKind": "document", "intentId": "intent:editor-revision-checkpoint",
        "endpoint": "/api/revision/editor-revisions/checkpoint", "readyText": "Document Editor ready",
        "surfaceText": "Group checkpoint queued", "intentClass": "manual",
        "manualAction": "document-editor-revision-checkpoint",
    },
    ("document", "editor-revision-copy"): {
        "hostKind": "document", "intentId": "intent:editor-revision-copy",
        "endpoint": "/api/revision/revision-groups/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/restore-preview", "readyText": "Document Editor ready",
        "surfaceText": "New historical copy saved", "intentClass": "manual",
        "manualAction": "document-editor-revision-copy",
    },
    ("document", "save-candidate-draft"): {
        "hostKind": "document", "intentId": "intent:save-candidate-draft",
        "endpoint": "/api/applications/docs/candidate-draft/write", "readyText": "Document Editor ready",
        "surfaceText": "Draft saved", "intentClass": "manual",
        "manualAction": "document-save-candidate-draft",
    },
    ("document", "lock-document"): {
        "hostKind": "document", "intentId": "intent:lock-document",
        "endpoint": "/api/applications/docs/candidate-draft/read", "readyText": "Document Editor ready",
        "surfaceText": "Locked: entire document", "intentClass": "manual",
        "manualAction": "document-lock-document",
    },
    ("document", "request-ai-proposal"): {
        "hostKind": "document", "intentId": "intent:request-ai-proposal",
        "endpoint": "/api/applications/docs/ai", "readyText": "Document Editor ready",
        "surfaceText": "Proposed document changes", "intentClass": "manual",
        "manualAction": "document-request-ai-proposal",
    },
    ("document", "apply-ai-proposal"): {
        "hostKind": "document", "intentId": "intent:apply-ai-proposal",
        "endpoint": "/api/applications/docs/ai", "readyText": "Document Editor ready",
        "surfaceText": "Document state applied", "intentClass": "manual",
        "manualAction": "document-apply-ai-proposal",
    },
    ("document", "export-epub"): {
        "hostKind": "document", "intentId": "intent:export-epub",
        "endpoint": "/api/applications/docs/candidate-draft/read", "readyText": "Document Editor ready",
        "surfaceText": "EPUB exported", "intentClass": "manual",
        "manualAction": "document-export-epub",
    },
    ("document", "export-pdf"): {
        "hostKind": "document", "intentId": "intent:export-pdf",
        "endpoint": "/api/applications/docs/export/pdf", "readyText": "Document Editor ready",
        "surfaceText": "PDF exported", "intentClass": "manual",
        "manualAction": "document-export-pdf",
    },
    ("document", "list-documents"): {
        "hostKind": "document", "intentId": "intent:list-documents",
        "endpoint": "/api/applications/docs/files", "readyText": "Document Editor ready",
        "surfaceText": "private-document-title", "intentClass": "manual",
        "manualAction": "document-list-documents",
    },
    ("document", "open-document"): {
        "hostKind": "document", "intentId": "intent:open-document",
        "endpoint": "/api/applications/docs/read", "readyText": "Document Editor ready",
        "surfaceText": "private-document-title", "intentClass": "manual",
        "manualAction": "document-open-document",
    },
    ("document", "open-scratchpad"): {
        "hostKind": "document", "intentId": "intent:open-scratchpad",
        "endpoint": "/api/applications/docs/candidate-draft/read", "readyText": "Document Editor ready",
        "surfaceText": "Scratchpad", "intentClass": "manual",
        "manualAction": "document-open-scratchpad",
    },
    ("code-editor", "list-files"): {
        "hostKind": "code-editor",
        "intentId": "intent:list-files",
        "endpoint": "/api/applications/editor/files",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-file.txt",
        "intentClass": "activation",
    },
    ("file-explorer", "load-roots"): {
        "hostKind": "file-manager",
        "intentId": "intent:load-roots",
        "endpoint": "/api/applications/file-explorer/roots",
        "readyText": "Semantic candidate ready",
        "surfaceText": "README.md",
        "intentClass": "activation",
    },
    ("task-manager", "refresh"): {
        "hostKind": "task-manager",
        "intentId": "intent:refresh",
        "endpoint": "/api/applications/task/overview",
        "readyText": "Task Manager ready",
        "surfaceText": "private-process-name",
        "intentClass": "activation",
    },
    ("code-editor", "browse-directory"): {
        "hostKind": "code-editor", "intentId": "intent:browse-directory",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "nested.txt", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-browse-directory",
    },
    ("code-editor", "save-source"): {
        "hostKind": "code-editor", "intentId": "intent:save-source",
        "endpoint": "/api/applications/editor/project/file/save", "readyText": "Semantic candidate ready",
        "surfaceText": "private-file.txt", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-save-source",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "aider-context"): {
        "hostKind": "code-editor", "intentId": "intent:aider-context",
        "endpoint": "/api/applications/aider/context", "readyText": "Semantic candidate ready",
        "surfaceText": "private-aider-context", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-aider-context",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "aider-jobs"): {
        "hostKind": "code-editor", "intentId": "intent:aider-jobs",
        "endpoint": "/api/applications/aider/jobs", "readyText": "Semantic candidate ready",
        "surfaceText": "private-aider-job", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-aider-jobs",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "run-aider"): {
        "hostKind": "code-editor", "intentId": "intent:run-aider",
        "endpoint": "/api/applications/aider/run", "readyText": "Semantic candidate ready",
        "surfaceText": "private-aider-run", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-run-aider",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "archive-aider-context"): {
        "hostKind": "code-editor", "intentId": "intent:archive-aider-context",
        "endpoint": "/api/applications/aider/context/archive", "readyText": "Semantic candidate ready",
        "surfaceText": "Aider context archived: private-aider-context", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-archive-aider-context",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "reset-aider-context"): {
        "hostKind": "code-editor", "intentId": "intent:reset-aider-context",
        "endpoint": "/api/applications/aider/context/reset", "readyText": "Semantic candidate ready",
        "surfaceText": "Aider context reset: private-aider-context", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-reset-aider-context",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "load-aider-archive"): {
        "hostKind": "code-editor", "intentId": "intent:load-aider-archive",
        "endpoint": "/api/applications/aider/context/load", "readyText": "Semantic candidate ready",
        "surfaceText": "Aider context loaded: archive-1", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-load-aider-archive",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "preview-aider-plan"): {
        "hostKind": "code-editor", "intentId": "intent:preview-aider-plan",
        "endpoint": "/api/applications/aider/prepare", "readyText": "Semantic candidate ready",
        "surfaceText": "private-aider-preview", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-preview-aider-plan",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "prepare-reviewed-change"): {
        "hostKind": "code-editor", "intentId": "intent:prepare-reviewed-change",
        "endpoint": "/api/applications/editor/project/transaction/prepare", "readyText": "Semantic candidate ready",
        "surfaceText": "cccccccccccccccccccccccccccccccc", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-prepare-reviewed-change",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "apply-reviewed-change"): {
        "hostKind": "code-editor", "intentId": "intent:apply-reviewed-change",
        "endpoint": "/api/applications/editor/project/transaction/apply", "readyText": "Semantic candidate ready",
        "surfaceText": "Applied reviewed change: private-file.txt", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-apply-reviewed-change",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "list-component-docs"): {
        "hostKind": "code-editor", "intentId": "intent:list-component-docs",
        "endpoint": "/api/applications/component-docs/manifest", "readyText": "Semantic candidate ready",
        "surfaceText": "private-component-doc", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-list-component-docs",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "read-component-doc"): {
        "hostKind": "code-editor", "intentId": "intent:read-component-doc",
        "endpoint": "/api/applications/component-docs/read", "readyText": "Semantic candidate ready",
        "surfaceText": "private-doc-content", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-read-component-doc",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "read-component-doc-viewport-config"): {
        "hostKind": "code-editor", "intentId": "intent:read-component-doc-viewport-config",
        "endpoint": "/api/applications/component-docs/viewport-config", "readyText": "Semantic candidate ready",
        "surfaceText": "incumbent-documentation-viewport-config", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-read-component-doc-viewport-config",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "run-component-doc-script"): {
        "hostKind": "code-editor", "intentId": "intent:run-component-doc-script",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "private-sandbox-result", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-run-component-doc-script",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "inspect-scm-component-contract"): {
        "hostKind": "code-editor", "intentId": "intent:inspect-scm-component-contract",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "scm-component-definition", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-inspect-scm-component-contract",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "inspect-scm-route-contract"): {
        "hostKind": "code-editor", "intentId": "intent:inspect-scm-route-contract",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "scm-route-definition", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-inspect-scm-route-contract",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "check-studio-draft"): {
        "hostKind": "code-editor", "intentId": "intent:check-studio-draft",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "studio-source-static-checks", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-check-studio-draft",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "preview-studio-serialization"): {
        "hostKind": "code-editor", "intentId": "intent:preview-studio-serialization",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "studio-clean-serialization-preview", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-preview-studio-serialization",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-runtime-mount"): {
        "hostKind": "code-editor", "intentId": "intent:studio-runtime-mount",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "semantic-code-editor-scm-kernel-result", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-runtime-mount",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-runtime-validate"): {
        "hostKind": "code-editor", "intentId": "intent:studio-runtime-validate",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "semantic-code-editor-scm-kernel-result", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-runtime-validate",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-runtime-serialize"): {
        "hostKind": "code-editor", "intentId": "intent:studio-runtime-serialize",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "semantic-code-editor-scm-kernel-result", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-runtime-serialize",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-runtime-repair"): {
        "hostKind": "code-editor", "intentId": "intent:studio-runtime-repair",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "semantic-code-editor-scm-kernel-result", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-runtime-repair",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-runtime-route-enter"): {
        "hostKind": "code-editor", "intentId": "intent:studio-runtime-route-enter",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "semantic-code-editor-scm-kernel-result", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-runtime-route-enter",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-runtime-stage"): {
        "hostKind": "code-editor", "intentId": "intent:studio-runtime-stage",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "semantic-code-editor-scm-kernel-result", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-runtime-stage",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-runtime-commit"): {
        "hostKind": "code-editor", "intentId": "intent:studio-runtime-commit",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "semantic-code-editor-scm-kernel-result", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-runtime-commit",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-runtime-route-leave"): {
        "hostKind": "code-editor", "intentId": "intent:studio-runtime-route-leave",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "semantic-code-editor-scm-kernel-result", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-runtime-route-leave",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-runtime-evidence"): {
        "hostKind": "code-editor", "intentId": "intent:studio-runtime-evidence",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "semantic-code-editor-scm-kernel-result", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-runtime-evidence",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-runtime-replay"): {
        "hostKind": "code-editor", "intentId": "intent:studio-runtime-replay",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "semantic-code-editor-scm-kernel-result", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-runtime-replay",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-proof-list"): {
        "hostKind": "code-editor", "intentId": "intent:studio-proof-list",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "private-file.txt", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-proof-list",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-proof-inspect"): {
        "hostKind": "code-editor", "intentId": "intent:studio-proof-inspect",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "mcel-semantic-scm-proof-inspection", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-proof-inspect",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-proof-export"): {
        "hostKind": "code-editor", "intentId": "intent:studio-proof-export",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "private-file.txt", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-proof-export",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-regression-run"): {
        "hostKind": "code-editor", "intentId": "intent:studio-regression-run",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "private-file.txt", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-regression-run",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "studio-repair-packet"): {
        "hostKind": "code-editor", "intentId": "intent:studio-repair-packet",
        "endpoint": "/api/applications/editor/files", "readyText": "Semantic candidate ready",
        "surfaceText": "mcel-semantic-scm-ai-repair-proposal", "intentClass": "manual",
        "activationIntentId": "intent:list-files", "manualAction": "code-editor-studio-repair-packet",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("code-editor", "open-source"): {
        "hostKind": "code-editor",
        "intentId": "intent:open-source",
        "endpoint": "/api/applications/editor/read",
        "readyText": "Semantic candidate ready",
        "surfaceText": "Private source",
        "intentClass": "manual",
        "activationIntentId": "intent:list-files",
        "manualAction": "code-editor-open-source",
        "adapterBoundary": "fake-monaco-adapter; real Monaco asset load not proven",
    },
    ("file-explorer", "preview-entry"): {
        "hostKind": "file-manager",
        "intentId": "intent:preview-entry",
        "endpoint": "/api/applications/file-explorer/read",
        "readyText": "Semantic candidate ready",
        "surfaceText": "Project documentation",
        "intentClass": "manual",
        "activationIntentId": "intent:load-roots",
        "manualAction": "file-explorer-preview-entry",
    },
    ("file-explorer", "browse"): {
        "hostKind": "file-manager", "intentId": "intent:browse",
        "endpoint": "/api/applications/file-explorer/list", "readyText": "Semantic candidate ready",
        "surfaceText": "README.md", "intentClass": "manual",
        "activationIntentId": "intent:load-roots", "manualAction": "file-explorer-browse",
    },
    ("file-explorer", "enter-directory"): {
        "hostKind": "file-manager", "intentId": "intent:enter-directory",
        "endpoint": "/api/applications/file-explorer/list", "readyText": "Semantic candidate ready",
        "surfaceText": "main.py", "intentClass": "manual",
        "activationIntentId": "intent:load-roots", "manualAction": "file-explorer-enter-directory",
    },
    ("file-explorer", "search"): {
        "hostKind": "file-manager", "intentId": "intent:search",
        "endpoint": "/api/applications/file-explorer/search", "readyText": "Semantic candidate ready",
        "surfaceText": "README.md", "intentClass": "manual",
        "activationIntentId": "intent:load-roots", "manualAction": "file-explorer-search",
    },
    ("file-explorer", "open-with"): {
        "hostKind": "file-manager", "intentId": "intent:open-with",
        "endpoint": "/api/applications/file-explorer/code-address", "readyText": "Semantic candidate ready",
        "surfaceText": "Navigation requested", "intentClass": "manual",
        "activationIntentId": "intent:load-roots", "manualAction": "file-explorer-open-with",
        "adapterBoundary": "fake-navigate-adapter; real navigation not proven",
    },
    ("file-explorer", "open-repository"): {
        "hostKind": "file-manager", "intentId": "intent:open-repository",
        "endpoint": "/api/applications/file-explorer/code-address", "readyText": "Semantic candidate ready",
        "surfaceText": "Navigation requested", "intentClass": "manual",
        "activationIntentId": "intent:load-roots", "manualAction": "file-explorer-open-repository",
        "adapterBoundary": "fake-navigate-adapter; real navigation not proven",
    },
    ("pantry", "list-items"): {
        "hostKind": "pantry",
        "intentId": "intent:list-items",
        "endpoint": "/api/applications/pantry/items",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-pantry-item",
        "intentClass": "manual",
        "activationIntentId": "intent:list-items",
        "manualAction": "pantry-list-items",
    },
    ("pantry", "shopping-list"): {
        "hostKind": "pantry", "intentId": "intent:shopping-list",
        "endpoint": "/api/applications/pantry/items", "readyText": "Semantic candidate ready",
        "surfaceText": "private-pantry-item", "intentClass": "manual",
        "activationIntentId": "intent:shopping-list", "manualAction": "pantry-shopping-list",
    },
    ("pantry", "expiring-items"): {
        "hostKind": "pantry", "intentId": "intent:expiring-items",
        "endpoint": "/api/applications/pantry/items", "readyText": "Semantic candidate ready",
        "surfaceText": "private-pantry-item", "intentClass": "manual",
        "activationIntentId": "intent:expiring-items", "manualAction": "pantry-expiring-items",
    },
    ("pantry", "add-item"): {
        "hostKind": "pantry", "intentId": "intent:add-item",
        "endpoint": "/api/applications/pantry/items", "readyText": "Semantic candidate ready",
        "surfaceText": "private-pantry-item", "intentClass": "manual",
        "activationIntentId": "intent:add-item", "manualAction": "pantry-add-item",
    },
    ("pantry", "adjust-quantity"): {
        "hostKind": "pantry", "intentId": "intent:adjust-quantity",
        "endpoint": "/api/applications/pantry/items", "readyText": "Semantic candidate ready",
        "surfaceText": "private-pantry-item", "intentClass": "manual",
        "activationIntentId": "intent:adjust-quantity", "manualAction": "pantry-adjust-quantity",
    },
    ("pantry", "update-settings"): {
        "hostKind": "pantry", "intentId": "intent:update-settings",
        "endpoint": "/api/applications/pantry/items", "readyText": "Semantic candidate ready",
        "surfaceText": "private-pantry-item", "intentClass": "manual",
        "activationIntentId": "intent:update-settings", "manualAction": "pantry-update-settings",
    },
    ("byzantine-scheduler", "list-chats"): {
        "hostKind": "byzantine-scheduler",
        "intentId": "intent:list-chats",
        "endpoint": "/api/applications/byzantine-scheduler/ledger",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat",
        "intentClass": "manual",
        "activationIntentId": "intent:list-chats",
        "manualAction": "byzantine-list-chats",
    },
    ("byzantine-scheduler", "list-obligations"): {
        "hostKind": "byzantine-scheduler",
        "intentId": "intent:list-obligations",
        "endpoint": "/api/applications/byzantine-scheduler/ledger",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat",
        "intentClass": "manual",
        "activationIntentId": "intent:list-obligations",
        "manualAction": "byzantine-list-obligations",
    },
    ("byzantine-scheduler", "list-findings"): {
        "hostKind": "byzantine-scheduler",
        "intentId": "intent:list-findings",
        "endpoint": "/api/applications/byzantine-scheduler/ledger",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat",
        "intentClass": "manual",
        "activationIntentId": "intent:list-findings",
        "manualAction": "byzantine-list-findings",
    },
    ("byzantine-scheduler", "list-remedies"): {
        "hostKind": "byzantine-scheduler",
        "intentId": "intent:list-remedies",
        "endpoint": "/api/applications/byzantine-scheduler/ledger",
        "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat",
        "intentClass": "manual",
        "activationIntentId": "intent:list-remedies",
        "manualAction": "byzantine-list-remedies",
    },
    ("byzantine-scheduler", "mark-questionable"): {
        "hostKind": "byzantine-scheduler", "intentId": "intent:mark-questionable",
        "endpoint": "/api/applications/byzantine-scheduler/ledger", "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat", "intentClass": "manual",
        "activationIntentId": "intent:mark-questionable", "manualAction": "byzantine-act-mark-questionable",
    },
    ("byzantine-scheduler", "grant-consent"): {
        "hostKind": "byzantine-scheduler", "intentId": "intent:grant-consent",
        "endpoint": "/api/applications/byzantine-scheduler/ledger", "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat", "intentClass": "manual",
        "activationIntentId": "intent:grant-consent", "manualAction": "byzantine-act-grant-consent",
    },
    ("byzantine-scheduler", "validate-work"): {
        "hostKind": "byzantine-scheduler", "intentId": "intent:validate-work",
        "endpoint": "/api/applications/byzantine-scheduler/ledger", "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat", "intentClass": "manual",
        "activationIntentId": "intent:validate-work", "manualAction": "byzantine-act-validate-work",
    },
    ("byzantine-scheduler", "update-policy"): {
        "hostKind": "byzantine-scheduler", "intentId": "intent:update-policy",
        "endpoint": "/api/applications/byzantine-scheduler/ledger", "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat", "intentClass": "manual",
        "activationIntentId": "intent:update-policy", "manualAction": "byzantine-act-update-policy",
    },
    ("byzantine-scheduler", "regenerate-work"): {
        "hostKind": "byzantine-scheduler", "intentId": "intent:regenerate-work",
        "endpoint": "/api/applications/byzantine-scheduler/ledger", "readyText": "Semantic candidate ready",
        "surfaceText": "private-scheduler-chat", "intentClass": "manual",
        "activationIntentId": "intent:regenerate-work", "manualAction": "byzantine-act-regenerate-work",
    },
    ("task-manager", "refresh-all"): {
        "hostKind": "task-manager", "intentId": "intent:refresh-all",
        "endpoint": "/api/applications/task/overview", "readyText": "Task Manager ready",
        "surfaceText": "private-process-name", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-read-refresh-all",
    },
    ("task-manager", "refresh-connections"): {
        "hostKind": "task-manager", "intentId": "intent:refresh-connections",
        "endpoint": "/api/applications/task/overview", "readyText": "Task Manager ready",
        "surfaceText": "private-connection", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-read-refresh-connections",
    },
    ("task-manager", "refresh-hardware"): {
        "hostKind": "task-manager", "intentId": "intent:refresh-hardware",
        "endpoint": "/api/applications/task/overview", "readyText": "Task Manager ready",
        "surfaceText": "private-hardware", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-read-refresh-hardware",
    },
    ("task-manager", "list-schedules"): {
        "hostKind": "task-manager", "intentId": "intent:list-schedules",
        "endpoint": "/api/applications/task/schedules", "readyText": "Task Manager ready",
        "surfaceText": "private-schedule-note", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-read-list-schedules",
    },
    ("task-manager", "server-status"): {
        "hostKind": "task-manager", "intentId": "intent:server-status",
        "endpoint": "/api/applications/task/overview", "readyText": "Task Manager ready",
        "surfaceText": "private-server-status", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-read-server-status",
    },
    ("task-manager", "task-ai"): {
        "hostKind": "task-manager", "intentId": "intent:task-ai",
        "endpoint": "/api/applications/task/ai", "readyText": "Task Manager ready",
        "surfaceText": "private-ai-brief", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-read-task-ai",
    },
    ("task-manager", "terminate-process"): {
        "hostKind": "task-manager", "intentId": "intent:terminate-process",
        "endpoint": "/api/applications/task/action", "readyText": "Task Manager ready",
        "surfaceText": "private-operation", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-op-terminate-process",
    },
    ("task-manager", "kill-process"): {
        "hostKind": "task-manager", "intentId": "intent:kill-process",
        "endpoint": "/api/applications/task/action", "readyText": "Task Manager ready",
        "surfaceText": "private-operation", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-op-kill-process",
    },
    ("task-manager", "start-server"): {
        "hostKind": "task-manager", "intentId": "intent:start-server",
        "endpoint": "/api/applications/task/action", "readyText": "Task Manager ready",
        "surfaceText": "private-operation", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-op-start-server",
    },
    ("task-manager", "restart-server"): {
        "hostKind": "task-manager", "intentId": "intent:restart-server",
        "endpoint": "/api/applications/task/action", "readyText": "Task Manager ready",
        "surfaceText": "private-operation", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-op-restart-server",
    },
    ("task-manager", "shutdown-server"): {
        "hostKind": "task-manager", "intentId": "intent:shutdown-server",
        "endpoint": "/api/applications/task/action", "readyText": "Task Manager ready",
        "surfaceText": "private-operation", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-op-shutdown-server",
    },
    ("task-manager", "create-schedule"): {
        "hostKind": "task-manager", "intentId": "intent:create-schedule",
        "endpoint": "/api/applications/task/schedule/create", "readyText": "Task Manager ready",
        "surfaceText": "schedule-created", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-op-create-schedule",
    },
    ("task-manager", "delete-schedule"): {
        "hostKind": "task-manager", "intentId": "intent:delete-schedule",
        "endpoint": "/api/applications/task/schedule/delete", "readyText": "Task Manager ready",
        "surfaceText": "Schedule deleted: schedule-1", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-op-delete-schedule",
    },
    ("task-manager", "run-schedule"): {
        "hostKind": "task-manager", "intentId": "intent:run-schedule",
        "endpoint": "/api/applications/task/schedule/run", "readyText": "Task Manager ready",
        "surfaceText": "private-operation", "intentClass": "manual",
        "activationIntentId": "intent:refresh", "manualAction": "task-op-run-schedule",
    },
    ("task-manager", "query-refresh"): {
        "hostKind": "task-manager",
        "intentId": "intent:refresh",
        "endpoint": "/api/applications/task/overview",
        "readyText": "Task Manager ready",
        "surfaceText": "private-process-name",
        "intentClass": "manual",
        "activationIntentId": "intent:refresh",
        "manualAction": "task-manager-query-refresh",
    },
}
BROWSER_CLAIM_IDS = (
    "browser.chromium-launched",
    "browser.page-ready",
    "browser.harness-init",
    "plugins.enabled-before-activation",
    "plugins.parity-identity",
    "plugins.regions-visible",
    "scenario.mode-switch-state",
    "scenario.mode-switch-surface",
    "scenario.mode-switch-style-geometry",
    "browser.console-errors",
    "network.no-live-effects",
    "trace.recorded",
)
SEMANTIC_BROWSER_CLAIM_IDS = (
    "browser.chromium-launched",
    "browser.page-ready",
    "browser.harness-init",
    "plugins.enabled-before-activation",
    "plugins.parity-identity",
    "plugins.regions-visible",
    "scenario.intent",
    "scenario.surface",
    "scenario.style-geometry",
    "browser.console-errors",
    "network.no-live-effects",
    "trace.recorded",
    "trace.redaction",
)
PLUGIN_ASSETS = (
    (
        "mcel-diagnostic-plugins",
        Path("main_computer/web/applications/scripts/mcel-diagnostic-plugins.js"),
        ("MCELDiagnosticPlugins", "mcel-hover-pointer"),
    ),
    (
        "mcel-app-parity",
        Path("main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"),
        ("MCELAppParityTrace", "mcel-app-parity"),
    ),
)
PLAYWRIGHT_INSTALL_HINT = (
    "python -m pip install playwright; python -m playwright install chromium"
)


class BrowserUnavailable(RuntimeError):
    """Raised when the browser dependency cannot run in this environment."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _log(step: str, status: str, where: Path | str, started: float) -> None:
    elapsed = time.monotonic() - started
    print(
        f"{_utc_now()} step={step} status={status} elapsed={elapsed:.3f}s where={where}",
        file=sys.stderr,
        flush=True,
    )


def make_claim(
    claim_id: str,
    status: str,
    evidence: Mapping[str, Any] | None = None,
    *,
    where: str,
) -> dict[str, Any]:
    """Build one claim-ledger row.

    ``status`` is one of ``PASS``, ``FAIL``, or ``SMOKE``.  SMOKE means the
    experiment could not prove the claim in this environment; it is never a
    quiet pass.
    """

    if status not in {"PASS", "FAIL", "SMOKE"}:
        raise ValueError(f"Unknown claim status: {status!r}")
    return {
        "id": claim_id,
        "status": status,
        "where": where,
        "evidence": dict(evidence or {}),
    }


def _status_from_claims(claims: Sequence[Mapping[str, Any]]) -> str:
    statuses = {str(claim.get("status") or "") for claim in claims}
    if "FAIL" in statuses:
        return "fail"
    if "SMOKE" in statuses:
        return "smoke"
    return "pass"


def exit_code_for_status(status: str) -> int:
    return {"pass": 0, "fail": 1, "smoke": 2}[status]


def _playwright_available() -> bool:
    try:
        return importlib.util.find_spec("playwright") is not None
    except (ImportError, AttributeError, ValueError):
        return False


def _browser_smoke_claims(reason: str, *, where: str, claim_ids: Sequence[str] = BROWSER_CLAIM_IDS) -> list[dict[str, Any]]:
    return [
        make_claim(
            claim_id,
            "SMOKE",
            {"reason": reason, "installHint": PLAYWRIGHT_INSTALL_HINT},
            where=where,
        )
        for claim_id in claim_ids
    ]


def _package_claims(
    repo: Path,
    app_id: str,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    claims: list[dict[str, Any]] = []
    try:
        catalog = build_application_package_catalog(repo)
    except Exception as exc:  # catalog authority failure is a named FAIL
        claims.append(
            make_claim(
                "package.catalog-valid",
                "FAIL",
                {"error": f"{type(exc).__name__}: {exc}"},
                where="mcel_apps/",
            )
        )
        return claims, None

    catalog_ok = bool(catalog.ok and not catalog.invalid_count and not catalog.errors)
    claims.append(
        make_claim(
            "package.catalog-valid",
            "PASS" if catalog_ok else "FAIL",
            {
                "packageCount": catalog.package_count,
                "validCount": catalog.valid_count,
                "invalidCount": catalog.invalid_count,
                "catalogFingerprint": catalog.fingerprint,
                "errors": [issue.to_dict() for issue in catalog.errors[:5]],
            },
            where="mcel_apps/",
        )
    )

    matches = [record for record in catalog.packages if record.app_id == app_id]
    record = matches[0] if len(matches) == 1 else None
    discovered = bool(record is not None and record.valid and record.fingerprint)
    claims.append(
        make_claim(
            "package.app-discovered",
            "PASS" if discovered else "FAIL",
            {
                "appId": app_id,
                "matchCount": len(matches),
                "packageRoot": record.package_root if record else None,
                "manifest": record.manifest if record else None,
                "fingerprint": record.fingerprint if record else None,
                "valid": record.valid if record else False,
                "errors": [issue.to_dict() for issue in record.errors[:5]] if record else [],
            },
            where=record.package_root if record else "mcel_apps/",
        )
    )
    if record is None:
        return claims, None

    conformance = dict(record.conformance or {})
    claims.append(
        make_claim(
            "package.conformance-declared",
            "PASS" if conformance else "FAIL",
            {
                "currentMode": conformance.get("currentMode"),
                "targetMode": conformance.get("targetMode"),
                "missingBridges": list(conformance.get("missingBridges") or []),
                "proofBoundary": (
                    "Declared conformance is recorded as evidence only; "
                    "this dev-loop scenario is not semantic-runtime-proven certification."
                ),
            },
            where=record.manifest,
        )
    )
    return claims, record.to_dict()


def _calculator_declared_intent_claim(repo: Path) -> dict[str, Any]:
    where = "mcel_apps/calculator/application.js"
    try:
        from main_computer.mcel_calculator_expanded_host import compile_expanded

        ir = compile_expanded(repo)
    except Exception as exc:
        return make_claim(
            "scenario.declared-intent",
            "FAIL",
            {"error": f"{type(exc).__name__}: {exc}"},
            where=where,
        )

    intents = {str(intent.get("id") or "") for intent in ir.get("intents") or []}
    states = {
        str(state.get("id") or ""): state
        for state in ir.get("states") or []
        if isinstance(state, Mapping)
    }
    mode_state = states.get("state:mode") or {}
    # The normalized IR shape has changed across compiler waves; accept the
    # declared intent plus the authored source values as the stable evidence.
    source = (repo / where).read_text(encoding="utf-8", errors="replace")
    declared_modes = [
        mode for mode in ("basic", "graphing", "symbolic", "help") if f'"{mode}"' in source
    ]
    passed = "intent:switch-mode" in intents and declared_modes == [
        "basic",
        "graphing",
        "symbolic",
        "help",
    ]
    return make_claim(
        "scenario.declared-intent",
        "PASS" if passed else "FAIL",
        {
            "intentId": "intent:switch-mode",
            "declaredIntentIds": sorted(intents),
            "modeStatePresent": bool(mode_state),
            "declaredModes": declared_modes,
        },
        where=where,
    )


def _plugin_asset_claim(repo: Path) -> dict[str, Any]:
    assets: list[dict[str, Any]] = []
    passed = True
    for plugin_id, relative_path, required_fragments in PLUGIN_ASSETS:
        path = repo / relative_path
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            passed = False
            assets.append(
                {
                    "pluginId": plugin_id,
                    "path": relative_path.as_posix(),
                    "present": False,
                    "error": str(exc),
                }
            )
            continue
        missing = [fragment for fragment in required_fragments if fragment not in text]
        if missing:
            passed = False
        assets.append(
            {
                "pluginId": plugin_id,
                "path": relative_path.as_posix(),
                "present": True,
                "bytes": len(text.encode("utf-8")),
                "missingFragments": missing,
            }
        )
    return make_claim(
        "plugins.assets-visible",
        "PASS" if passed else "FAIL",
        {"assets": assets},
        where="main_computer/web/applications/scripts/",
    )


def _calculator_init_script(repo: Path) -> str:
    diagnostic_source = (
        repo / "main_computer/web/applications/scripts/mcel-diagnostic-plugins.js"
    ).read_text(encoding="utf-8")
    parity_source = (
        repo / "main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"
    ).read_text(encoding="utf-8")
    boot_source = r"""
(() => {
  "use strict";
  const boot = {
    phase: "add_init_script",
    startedAtMs: performance.now(),
    parityEnableRequestedAtMs: null,
    parityEnabledAtMs: null,
    parityEnableError: null,
    hoverEnableRequestedAtMs: null,
    hoverEnabledAtMs: null,
    hoverEnableError: null,
    expandedAssignedAtMs: null
  };
  window.__mcelDevLoopBoot = boot;
  window.__mcelDevLoopFetchRequests = [];
  window.__mcelDevLoopNavigations = [];
  window.__mcelDevLoopNavigate = (route, context) => { window.__mcelDevLoopNavigations.push({route:String(route),appId:String(context?.appId||"")}); return true; };
  let expandedValue;
  Object.defineProperty(window, "__mcelExpanded", {
    configurable: true,
    enumerable: true,
    get() { return expandedValue; },
    set(value) {
      expandedValue = value;
      if (boot.expandedAssignedAtMs === null) {
        boot.expandedAssignedAtMs = performance.now();
      }
    }
  });
  const data = new Map();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (key) => data.get(String(key)) ?? null,
      setItem: (key, value) => data.set(String(key), String(value)),
      removeItem: (key) => data.delete(String(key)),
      clear: () => data.clear(),
      key: (index) => [...data.keys()][index] ?? null,
      get length() { return data.size; }
    }
  });
  window.fetch = async (input, options = {}) => {
    const raw = typeof input === "string" ? input : String(input?.url || input || "");
    let path = raw;
    try { path = new URL(raw, "http://127.0.0.1/").pathname; } catch (_) {}
    window.__mcelDevLoopFetchRequests.push({
      path,
      method: String(options?.method || input?.method || "GET").toUpperCase(),
      fakeCapabilityHost: true
    });
    let payload = {ok: true, status: "ready", source: "mcel-dev-loop-fake-capability-host"};
    if (path.includes("/ai/capacity")) {
      payload = {ok: true, busy: false, available_now: true, active_run_count: 0,
        max_local_concurrency: 1, source: "mcel-dev-loop-fake-capability-host"};
    } else if (path === "/api/activity/snapshot") {
      payload = {ok: true, events: [], source: "mcel-dev-loop-fake-capability-host"};
    } else if (path === "/api/activity/ollama-ps") {
      payload = {ok: true, models: [], source: "mcel-dev-loop-fake-capability-host"};
    } else if (path.endsWith("/mathics/evaluate")) {
      payload = {ok: true, result_text: "x^2 / 2", source: "mcel-dev-loop-fake-capability-host"};
    } else if (path.endsWith("/cell/evaluate")) {
      payload = {ok: true, status: "completed", output_cell: {id: "dev-loop-fake", type: "output",
        status: "ok", parts: [{id: "dev-loop-fake-part", kind: "text", title: "Fake",
        content: "Deterministic dev-loop fake capability response."}]}};
    }
    return new Response(JSON.stringify(payload), {
      status: 200,
      headers: {"Content-Type": "application/json"}
    });
  };
})();
"""
    enable_source = r"""
(() => {
  "use strict";
  const boot = window.__mcelDevLoopBoot;
  const plugins = window.MCELDiagnosticPlugins;
  if (!boot || !plugins) return;
  try { plugins.configure("mcel-hover-pointer", {scope: "#mcel-expanded-root"}); } catch (_) {}
  boot.parityEnableRequestedAtMs = performance.now();
  Promise.resolve(plugins.enable("mcel-app-parity"))
    .then(() => { boot.parityEnabledAtMs = performance.now(); })
    .catch((error) => { boot.parityEnableError = String(error?.message || error); });
  let hoverRequested = false;
  const enableHover = () => {
    if (hoverRequested || !document.querySelector("#mcel-expanded-root")) return;
    hoverRequested = true;
    boot.hoverEnableRequestedAtMs = performance.now();
    Promise.resolve(plugins.enable("mcel-hover-pointer"))
      .then(() => { boot.hoverEnabledAtMs = performance.now(); })
      .catch((error) => { boot.hoverEnableError = String(error?.message || error); });
  };
  const hoverTimer = setInterval(() => {
    enableHover();
    if (hoverRequested) clearInterval(hoverTimer);
  }, 5);
  document.addEventListener("DOMContentLoaded", enableHover, {once: true});
  enableHover();
})();
"""
    return "\n".join((boot_source, diagnostic_source, parity_source, enable_source))


_SNAPSHOT_SCRIPT = r"""
() => {
  const root = document.querySelector("#mcel-expanded-root");
  const isVisible = (element) => {
    if (!element) return false;
    const style = getComputedStyle(element);
    const rect = element.getBoundingClientRect();
    return style.display !== "none" && style.visibility !== "hidden" &&
      rect.width > 0 && rect.height > 0;
  };
  const describe = (element) => {
    if (!element) return null;
    const style = getComputedStyle(element);
    const rect = element.getBoundingClientRect();
    return {
      visible: isVisible(element),
      rect: {
        left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom,
        width: rect.width, height: rect.height
      },
      computedStyle: {
        display: style.display,
        visibility: style.visibility,
        overflowX: style.overflowX,
        overflowY: style.overflowY,
        backgroundColor: style.backgroundColor,
        color: style.color
      }
    };
  };
  const regions = [...document.querySelectorAll("[data-mcel-region]")].map((element) => ({
    id: element.getAttribute("data-mcel-region") || "",
    purpose: element.getAttribute("data-mcel-purpose") || "",
    visible: isVisible(element)
  }));
  const forms = {};
  for (const intent of ["evaluate", "draw-graph", "evaluate-symbolic"]) {
    forms[intent] = isVisible(document.querySelector(`form[data-intent="intent:${intent}"]`));
  }
  const modeButtons = [...document.querySelectorAll("[data-mcel-mode-tabs] button[data-value]")]
    .map((button) => ({
      value: button.getAttribute("data-value") || "",
      visible: isVisible(button),
      ariaPressed: button.getAttribute("aria-pressed"),
      ariaSelected: button.getAttribute("aria-selected"),
      className: String(button.className || "").slice(0, 120)
    }));
  const modeSelect = document.querySelector('select[data-intent="intent:switch-mode"]');
  const plugins = window.MCELDiagnosticPlugins?.list?.() || [];
  const parityStatus = window.MCELAppParityTrace?.status?.() || null;
  const parityTrace = window.MCELAppParityTrace?.exportTrace?.() || null;
  let hover = null;
  try {
    const trace = window.MCELDiagnosticPlugins?.exportHoverTrace?.();
    if (trace) {
      hover = {
        recording: trace.recording === true,
        scope: trace.scope || "",
        eventCounts: trace.summary?.eventCounts || {},
        eventCount: Array.isArray(trace.events) ? trace.events.length : 0
      };
    }
  } catch (error) {
    hover = {error: String(error?.message || error)};
  }
  const findings = (window.MCELDiagnosticPlugins?.findings?.() || []).slice(-20).map((finding) => ({
    pluginId: finding.pluginId || "",
    code: finding.code || "",
    severity: finding.severity || ""
  }));
  return {
    appId: window.__mcelExpanded?.appId || "",
    diagnosticText: document.querySelector("#mcel-expanded-diagnostic")?.textContent?.trim() || "",
    mode: window.__mcelExpanded?.app?.readState?.("state:mode") || "",
    rootPresent: !!root,
    regions,
    visibleRegionIds: regions.filter((region) => region.visible).map((region) => region.id),
    forms,
    modeButtons,
    modeSelectValue: modeSelect?.value || "",
    modeRegion: describe(document.querySelector('[data-mcel-region$=".mode"], [data-mcel-purpose="mode-control"]')),
    rootBox: describe(root),
    horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    viewport: {width: window.innerWidth, height: window.innerHeight},
    plugins: plugins.map((plugin) => ({
      id: plugin.id,
      enabled: plugin.enabled === true,
      availability: plugin.availability || ""
    })),
    parityStatus,
    parityIdentity: parityTrace?.identity || parityStatus?.app || null,
    parityEventCounts: parityTrace?.eventCounts || {},
    parityEventCount: Array.isArray(parityTrace?.events) ? parityTrace.events.length : 0,
    hover,
    findings,
    boot: window.__mcelDevLoopBoot || null,
    fetchRequests: window.__mcelDevLoopFetchRequests || []
  };
}
"""


def _select_calculator_mode(page: Any, mode: str) -> None:
    tabs = page.locator(f'[data-mcel-mode-tabs] button[data-value="{mode}"]')
    if tabs.count() and tabs.first.is_visible():
        tabs.first.click()
    else:
        page.locator('select[data-intent="intent:switch-mode"]').select_option(mode)
    page.wait_for_function(
        "(expected) => window.__mcelExpanded?.app?.readState?.('state:mode') === expected",
        arg=mode,
        timeout=10_000,
    )
    page.wait_for_timeout(200)


def _run_calculator_browser_scenario(
    repo: Path,
    *,
    headed: bool = False,
) -> dict[str, Any]:
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserUnavailable(f"Playwright Python package is unavailable: {exc}") from exc

    try:
        from main_computer.mcel_calculator_expanded_host import render_expanded_page

        html = render_expanded_page(repo)
        init_script = _calculator_init_script(repo)
    except Exception as exc:
        return {
            "browser": {"engine": "playwright-chromium", "headless": not headed},
            "claims": [
                make_claim(
                    "browser.chromium-launched",
                    "SMOKE",
                    {"reason": "Calculator page could not be rendered before browser launch."},
                    where="main_computer/mcel_calculator_expanded_host.py",
                ),
                make_claim(
                    "browser.page-ready",
                    "FAIL",
                    {"error": f"{type(exc).__name__}: {exc}"},
                    where="main_computer/mcel_calculator_expanded_host.py",
                ),
                *[
                    make_claim(
                        claim_id,
                        "SMOKE",
                        {"reason": "Calculator page render failed before the scenario could run."},
                        where="mcel_apps/calculator/",
                    )
                    for claim_id in BROWSER_CLAIM_IDS[2:]
                ],
            ],
            "trace": {},
        }

    page_errors: list[str] = []
    console_errors: list[str] = []
    external_requests: list[str] = []

    with sync_playwright() as playwright:
        launch_attempts: list[dict[str, Any]] = [{"headless": not headed}]
        executable = (
            os.environ.get("MCEL_CHROMIUM_EXECUTABLE")
            or os.environ.get("CHROMIUM_EXECUTABLE")
            or shutil.which("chromium")
            or shutil.which("chromium-browser")
            or shutil.which("google-chrome")
            or shutil.which("msedge")
        )
        if executable:
            launch_attempts.append(
                {
                    "headless": not headed,
                    "executable_path": executable,
                    "args": [
                        "--no-sandbox",
                        "--disable-setuid-sandbox",
                        "--disable-dev-shm-usage",
                        "--no-proxy-server",
                        "--proxy-bypass-list=*",
                    ],
                }
            )
        browser = None
        launch_errors: list[str] = []
        for launch_options in launch_attempts:
            try:
                browser = playwright.chromium.launch(**launch_options)
                break
            except PlaywrightError as exc:
                launch_errors.append(str(exc)[:1000])
        if browser is None:
            raise BrowserUnavailable(
                "Playwright Chromium is unavailable. Run: python -m playwright install chromium. "
                + " | ".join(launch_errors[-2:])
            )

        browser_meta = {
            "engine": "playwright-chromium",
            "version": browser.version,
            "headless": not headed,
        }
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 900})

            calculator_url = "http://127.0.0.1:8765/applications/calculator?mcel_trace=1"

            def route_handler(route: Any) -> None:
                url = route.request.url
                if url.startswith("http://127.0.0.1:8765/applications/calculator"):
                    route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
                elif url.startswith(("http://", "https://")):
                    external_requests.append(url.split("?", 1)[0])
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", route_handler)
            page = context.new_page()
            page.on("pageerror", lambda exc: page_errors.append(str(exc)[:1000]))
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text[:1000])
                if msg.type == "error"
                else None,
            )
            page.add_init_script(init_script)
            snapshots: dict[str, Any] = {}
            page_error: str | None = None
            try:
                page.goto(calculator_url, wait_until="domcontentloaded", timeout=30_000)
                page.wait_for_function(
                    "window.__mcelExpanded?.appId === 'calculator' && "
                    "document.querySelector('#mcel-expanded-diagnostic')?.textContent?.includes('ready')",
                    timeout=30_000,
                )
                page.wait_for_timeout(250)
                snapshots["basic"] = page.evaluate(_SNAPSHOT_SCRIPT)
                for mode in ("graphing", "symbolic", "basic"):
                    _select_calculator_mode(page, mode)
                    snapshots[mode if mode != "basic" else "basic-return"] = page.evaluate(
                        _SNAPSHOT_SCRIPT
                    )
            except Exception as exc:  # page/assertion failures are claim FAILs
                page_error = f"{type(exc).__name__}: {exc}"
                try:
                    snapshots.setdefault("failure", page.evaluate(_SNAPSHOT_SCRIPT))
                except Exception:
                    pass
            finally:
                context.close()
        finally:
            browser.close()

    initial = snapshots.get("basic") or snapshots.get("failure") or {}
    graphing = snapshots.get("graphing") or {}
    symbolic = snapshots.get("symbolic") or {}
    basic_return = snapshots.get("basic-return") or {}
    final = basic_return or symbolic or graphing or initial
    sequence = [
        initial.get("mode"),
        graphing.get("mode"),
        symbolic.get("mode"),
        basic_return.get("mode"),
    ]
    plugin_enabled = {
        str(plugin.get("id")): plugin.get("enabled") is True
        for plugin in initial.get("plugins") or []
        if isinstance(plugin, Mapping)
    }
    boot = initial.get("boot") or {}
    expanded_assigned = boot.get("expandedAssignedAtMs")
    parity_enabled = boot.get("parityEnabledAtMs")
    hover_enabled = boot.get("hoverEnabledAtMs")
    enabled_before_activation = bool(
        boot.get("phase") == "add_init_script"
        and plugin_enabled.get("mcel-app-parity")
        and plugin_enabled.get("mcel-hover-pointer")
        and isinstance(expanded_assigned, (int, float))
        and isinstance(parity_enabled, (int, float))
        and isinstance(hover_enabled, (int, float))
        and parity_enabled <= expanded_assigned
        and hover_enabled <= expanded_assigned
    )
    parity_identity = final.get("parityIdentity") or initial.get("parityIdentity") or {}
    regions = initial.get("regions") or []
    visible_region_ids = initial.get("visibleRegionIds") or []
    surface_pass = bool(
        (initial.get("forms") or {}).get("evaluate") is True
        and (initial.get("forms") or {}).get("draw-graph") is False
        and (graphing.get("forms") or {}).get("draw-graph") is True
        and (graphing.get("forms") or {}).get("evaluate") is False
        and (symbolic.get("forms") or {}).get("evaluate-symbolic") is True
        and (symbolic.get("forms") or {}).get("draw-graph") is False
        and (basic_return.get("forms") or {}).get("evaluate") is True
    )

    def style_geometry_ok(snapshot: Mapping[str, Any]) -> bool:
        mode_region = snapshot.get("modeRegion") or {}
        rect = mode_region.get("rect") or {}
        style = mode_region.get("computedStyle") or {}
        return bool(
            mode_region.get("visible") is True
            and float(rect.get("width") or 0) > 0
            and float(rect.get("height") or 0) > 0
            and style.get("display") != "none"
            and style.get("visibility") != "hidden"
            and snapshot.get("horizontalOverflow") is False
        )

    style_pass = all(
        style_geometry_ok(snapshot)
        for snapshot in (initial, graphing, symbolic, basic_return)
        if snapshot
    ) and bool(initial and graphing and symbolic and basic_return)
    fetch_requests = final.get("fetchRequests") or []
    claims = [
        make_claim(
            "browser.chromium-launched",
            "PASS",
            browser_meta,
            where="main_computer/mcel_dev_loop.py",
        ),
        make_claim(
            "browser.page-ready",
            "PASS" if page_error is None and initial.get("appId") == "calculator" else "FAIL",
            {
                "appId": initial.get("appId"),
                "diagnosticText": initial.get("diagnosticText"),
                "error": page_error,
            },
            where="mcel_apps/calculator/",
        ),
        make_claim(
            "browser.harness-init",
            "PASS" if boot.get("phase") == "add_init_script" else "FAIL",
            {"boot": boot, "url": "http://127.0.0.1:8765/applications/calculator?mcel_trace=1"},
            where="main_computer/mcel_dev_loop.py",
        ),
        make_claim(
            "plugins.enabled-before-activation",
            "PASS" if enabled_before_activation else "FAIL",
            {
                "boot": boot,
                "pluginEnabled": plugin_enabled,
                "activationTimestampProxy": "window.__mcelExpanded assignment",
            },
            where="main_computer/web/applications/scripts/mcel-diagnostic-plugins.js",
        ),
        make_claim(
            "plugins.parity-identity",
            "PASS" if parity_identity.get("app") == "calculator" else "FAIL",
            {
                "expectedApp": "calculator",
                "parityIdentity": parity_identity,
                "parityStatus": final.get("parityStatus") or initial.get("parityStatus"),
            },
            where="main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js",
        ),
        make_claim(
            "plugins.regions-visible",
            "PASS" if regions and visible_region_ids else "FAIL",
            {
                "regionCount": len(regions),
                "visibleRegionCount": len(visible_region_ids),
                "visibleRegionIds": visible_region_ids[:20],
            },
            where="mcel_apps/calculator/application.html",
        ),
        make_claim(
            "scenario.mode-switch-state",
            "PASS" if sequence == ["basic", "graphing", "symbolic", "basic"] else "FAIL",
            {"expectedSequence": ["basic", "graphing", "symbolic", "basic"], "observedSequence": sequence},
            where="mcel_apps/calculator/application.js",
        ),
        make_claim(
            "scenario.mode-switch-surface",
            "PASS" if surface_pass else "FAIL",
            {
                "basicForms": initial.get("forms"),
                "graphingForms": graphing.get("forms"),
                "symbolicForms": symbolic.get("forms"),
                "basicReturnForms": basic_return.get("forms"),
            },
            where="mcel_apps/calculator/application.html",
        ),
        make_claim(
            "scenario.mode-switch-style-geometry",
            "PASS" if style_pass else "FAIL",
            {
                "basicModeRegion": initial.get("modeRegion"),
                "graphingModeRegion": graphing.get("modeRegion"),
                "symbolicModeRegion": symbolic.get("modeRegion"),
                "basicReturnModeRegion": basic_return.get("modeRegion"),
                "horizontalOverflow": {
                    "basic": initial.get("horizontalOverflow"),
                    "graphing": graphing.get("horizontalOverflow"),
                    "symbolic": symbolic.get("horizontalOverflow"),
                    "basicReturn": basic_return.get("horizontalOverflow"),
                },
            },
            where="mcel_apps/calculator/application.html",
        ),
        make_claim(
            "browser.console-errors",
            "PASS" if not page_errors and not console_errors else "FAIL",
            {"pageErrors": page_errors[:10], "consoleErrors": console_errors[:10]},
            where="mcel_apps/calculator/",
        ),
        make_claim(
            "network.no-live-effects",
            "PASS" if not external_requests else "FAIL",
            {
                "externalRequests": external_requests[:20],
                "fakeCapabilityRequests": fetch_requests[:20],
            },
            where="main_computer/mcel_dev_loop.py",
        ),
        make_claim(
            "trace.recorded",
            "PASS" if int(final.get("parityEventCount") or 0) > 0 else "FAIL",
            {
                "parityEventCount": final.get("parityEventCount"),
                "parityEventCounts": final.get("parityEventCounts"),
                "hover": final.get("hover"),
                "findings": final.get("findings"),
            },
            where="main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js",
        ),
    ]
    return {
        "browser": browser_meta,
        "claims": claims,
        "trace": {
            "modeSequence": sequence,
            "parityIdentity": parity_identity,
            "parityEventCount": final.get("parityEventCount"),
            "parityEventCounts": final.get("parityEventCounts"),
            "hover": final.get("hover"),
            "findings": final.get("findings"),
        },
    }



def _semantic_declared_intent_claim(repo: Path, app_id: str, scenario: str) -> dict[str, Any]:
    spec = SEMANTIC_SCENARIOS[(app_id, scenario)]
    where = f"mcel_apps/{app_id}/application.js"
    try:
        if str(spec["hostKind"]) == "document":
            from main_computer.mcel_document_candidate_host import compile_document_candidate

            ir = compile_document_candidate(repo)
        elif str(spec["hostKind"]) == "onlyoffice":
            from main_computer.mcel_onlyoffice_application import compile_onlyoffice

            ir = compile_onlyoffice(repo)
        elif str(spec["hostKind"]) == "web-studio":
            from main_computer.mcel_web_studio_application import compile_web_studio

            ir = compile_web_studio(repo)
        elif str(spec["hostKind"]) == "wallet":
            from main_computer.mcel_wallet_application import compile_wallet_application

            ir, _composition = compile_wallet_application(repo)
        elif str(spec["hostKind"]) == "email":
            from main_computer.mcel_email_application import compile_email_application

            ir, _composition = compile_email_application(repo)
        elif str(spec["hostKind"]) == "revision-control":
            from main_computer.mcel_revision_control_application import compile_revision_control

            ir = compile_revision_control(repo)
        elif str(spec["hostKind"]) == "slh":
            from main_computer.mcel_slh_application import compile_slh_application

            ir, _composition = compile_slh_application(repo)
        else:
            from main_computer.mcel_semantic_other_apps_host import compile_semantic_app

            ir = compile_semantic_app(str(spec["hostKind"]))
    except Exception as exc:
        return make_claim(
            "scenario.declared-intent",
            "FAIL",
            {"error": f"{type(exc).__name__}: {exc}"},
            where=where,
        )
    intents = {str(intent.get("id") or "") for intent in ir.get("intents") or []}
    return make_claim(
        "scenario.declared-intent",
        "PASS" if spec["intentId"] in intents else "FAIL",
        {
            "intentId": spec["intentId"],
            "intentClass": spec.get("intentClass", "activation"),
            "declaredIntentIds": sorted(intents),
            "hostKind": spec["hostKind"],
        },
        where=where,
    )


def _semantic_init_script(repo: Path) -> str:
    diagnostic_source = (
        repo / "main_computer/web/applications/scripts/mcel-diagnostic-plugins.js"
    ).read_text(encoding="utf-8")
    parity_source = (
        repo / "main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"
    ).read_text(encoding="utf-8")
    boot_source = r"""
(() => {
  "use strict";
  const boot = {phase:"add_init_script",startedAtMs:performance.now(),
    parityEnableRequestedAtMs:null,parityEnabledAtMs:null,parityEnableError:null,
    hoverEnableRequestedAtMs:null,hoverEnabledAtMs:null,hoverEnableError:null,
    workbenchAssignedAtMs:null};
  window.__mcelDevLoopBoot = boot;
  window.__mcelDevLoopFetchRequests = [];
  window.__mcelDevLoopNavigations = [];
  window.__mcelDevLoopNavigate = (route, context) => { window.__mcelDevLoopNavigations.push({route:String(route),appId:String(context?.appId||"")}); return true; };
  let workbenchValue;
  Object.defineProperty(window, "__mcelWorkbench", {configurable:true,enumerable:true,
    get(){return workbenchValue;},
    set(value){workbenchValue=value;if(boot.workbenchAssignedAtMs===null)boot.workbenchAssignedAtMs=performance.now();}});
  const data = new Map();
  Object.defineProperty(window, "localStorage", {configurable:true,value:{
    getItem:(key)=>data.get(String(key))??null,
    setItem:(key,value)=>data.set(String(key),String(value)),
    removeItem:(key)=>data.delete(String(key)),clear:()=>data.clear(),
    key:(index)=>[...data.keys()][index]??null,get length(){return data.size;}}});
  window.fetch = async (input, options={}) => {
    const raw = typeof input === "string" ? input : String(input?.url || input || "");
    let path = raw; try { path = new URL(raw, "http://127.0.0.1/").pathname; } catch (_) {}
    window.__mcelDevLoopFetchRequests.push({path,method:String(options?.method||input?.method||"GET").toUpperCase(),fakeCapabilityHost:true});
    let requestBody={}; try { requestBody=JSON.parse(options?.body||"{}"); } catch (_) {}
    let payload = {ok:true,source:"mcel-dev-loop-fake-capability-host"};
    if (path === "/api/applications/editor/files") {
      const dir=String(requestBody.path||"");
      payload = dir==="src" ? {ok:true,path:"src",entries:[{path:"src/nested.txt",name:"nested.txt",kind:"file"}]}
        : {ok:true,path:"",entries:[{path:"private-file.txt",name:"private-file.txt",kind:"file"},{path:"src",name:"src",kind:"dir"}]};
    } else if (path === "/api/applications/editor/project/file/save") {
      const digestText=async t=>[...new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(t)))].map(b=>b.toString(16).padStart(2,"0")).join("");
      const before=await digestText("# Private source"), after=await digestText(String(requestBody.replacement_text||""));
      payload = {ok:true,schema:"mcel-code-editor-file-save-v1",state:"applied",status:"pass",
        handle:"a".repeat(32),savedPath:requestBody.path,changedFiles:[requestBody.path],
        receipt:{ok:true,rollback_required:false,transaction_id:"b".repeat(24),
          files:[{path:requestBody.path,operation:"modify",before_sha256:before,after_sha256:after,written_sha256:after}]}};
    } else if (path === "/api/applications/file-explorer/roots") {
      payload = {ok:true,roots:[{id:"workspace",label:"Workspace"}]};
    } else if (path === "/api/applications/file-explorer/list") {
      const rel=String(requestBody.relative_path||"");
      payload = {ok:true,root_id:String(requestBody.root_id||"workspace"),relative_path:rel,entries:rel==="src"?[{relative_path:"src/main.py",name:"main.py",kind:"file"}]:[{relative_path:"README.md",name:"README.md",kind:"file",suggested_app:"code-editor"},{relative_path:"src",name:"src",kind:"directory"}]};
    } else if (path === "/api/applications/file-explorer/search") {
      payload = {ok:true,root_id:String(requestBody.root_id||"workspace"),results:[{relative_path:"README.md",name:"README.md",kind:"file",suggested_app:"code-editor"}]};
    } else if (path === "/api/applications/aider/context") {
      payload = {ok:true,active:{id:"private-aider-context",repo_dir:"."},archives:[{id:"archive-1",repo_dir:"."}],activities:[]};
    } else if (path === "/api/applications/aider/jobs") {
      payload = {ok:true,activities:[{id:"private-aider-job",status:"accepted"}]};
    } else if (path === "/api/applications/aider/run") {
      payload = {ok:true,accepted:true,job:{id:"private-aider-run"}};
    } else if (path === "/api/applications/aider/context/archive" || path === "/api/applications/aider/context/reset" || path === "/api/applications/aider/context/load") {
      payload = {ok:true,active:{id:"private-aider-context",repo_dir:"."},archives:[{id:"archive-1",repo_dir:"."}]};
    } else if (path === "/api/applications/aider/prepare") {
      payload = {ok:true,command:["aider","private-aider-preview"]};
    } else if (path === "/api/applications/editor/project/transaction/prepare") {
      payload = {ok:true,schema:"mcel-code-editor-project-transaction-v1",state:"prepared",handle:"c".repeat(32),transaction:{transaction_id:"txn-1"}};
    } else if (path === "/api/applications/editor/project/transaction/apply") {
      const digestText=async t=>[...new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(t)))].map(b=>b.toString(16).padStart(2,"0")).join("");
      const before=await digestText("# Private source"), after=await digestText("# Private source edited");
      payload = {ok:true,schema:"mcel-code-editor-project-transaction-v1",state:"applied",handle:"c".repeat(32),changedFiles:["private-file.txt"],
        receipt:{ok:true,rollback_required:false,files:[{path:"private-file.txt",operation:"modify",before_sha256:before,after_sha256:after,written_sha256:after}]}};
    } else if (path === "/api/applications/component-docs/manifest") {
      payload = {ok:true,entries:[{id:"doc-1",title:"private-component-doc"}]};
    } else if (path === "/api/applications/component-docs/read") {
      payload = {ok:true,id:requestBody.id,exists:true,content_type:"text/html",content:"private-doc-content"};
    } else if (path === "/api/applications/component-docs/viewport-config") {
      payload = {ok:true,config:{default_snap_mode:"fit",presets:{fit:{max_width:800,max_height:600}}}};
    } else if (path === "/api/applications/docs/files") {
      payload = {ok:true,documents:[{path:"private-document.md",title:"private-document-title",kind:"markdown"}]};
    } else if (path === "/api/applications/docs/read") {
      payload = {ok:true,path:requestBody.path,title:"private-document-title",kind:"markdown",content:"# private-document-title",content_hash:"abc",mtime:1};
    } else if (path === "/api/applications/docs/candidate-draft/read") {
      payload = {ok:true,path:String(requestBody.path||""),exists:false,token:"token-1"};
    } else if (path === "/api/applications/docs/candidate-draft/write") {
      payload = {ok:true,path:String(requestBody.path||""),token:"a00f1dd204b5f45705bf569147e5678313877ffede6a90c4c2f1d3ae679eccef"};
    } else if (path === "/api/applications/docs/ai") {
      payload = {ok:true,content:"private-ai",suggestion:{operation:"transform_document",changes:{html:"<p>private-ai-proposal</p>"}}};
    } else if (path === "/api/applications/docs/export/pdf") {
      return new Response(new Blob(["%PDF-fake"],{type:"application/pdf"}),{status:200,headers:{"Content-Type":"application/pdf"}});
    } else if (path === "/api/revision/editor-revisions") {
      const q=new URL(raw,"http://127.0.0.1/").searchParams;
      payload = {ok:true,kind:q.get("kind"),path:q.get("path"),source:"private-source",member_id:"b".repeat(32),
        group:{id:"a".repeat(32),name:"private-revision-group",version:1,paused:false,policy:{commit:"manual",publication:false}},
        observed_current:true,persisted_sha256:"a00f1dd204b5f45705bf569147e5678313877ffede6a90c4c2f1d3ae679eccef",
        saved:{sha:"a00f1dd204b5f45705bf569147e5678313877ffede6a90c4c2f1d3ae679eccef"},
        history:[{revision:"a".repeat(40),at:1700000000,size:99,sha256:"f9d93de14884a04eb3e41bc1408ef1247039962708787b5032c64f7aab2f3561"}]};
    } else if (path === "/api/revision/editor-revisions/checkpoint") {
      payload = {ok:true,job:{id:"private-checkpoint-job"}};
    } else if (path.startsWith("/api/revision/revision-groups/")) {
      const q=new URL(raw,"http://127.0.0.1/").searchParams;
      payload = {ok:true,revision:q.get("revision"),member_id:q.get("member_id"),sha256:"f9d93de14884a04eb3e41bc1408ef1247039962708787b5032c64f7aab2f3561",size:99,offset:0,next_offset:null,overwrites_live_source:false,content_base64:"eyJwYXRoIjoicHJpdmF0ZS1kb2N1bWVudC5tZCIsImZvcm1hdCI6MSwiaHRtbCI6IjxwPnByaXZhdGUtaGlzdG9yeTwvcD4iLCJsYXlvdXQiOnt9LCJtZXRhZGF0YSI6e319"};
    } else if (path === "/api/applications/onlyoffice/files") {
      payload = {ok:true,files:[{path:"private-workbook.xlsx",bytes:1234},{path:"Chat variables-"+"a".repeat(32)+".xlsx",bytes:99}]};
    } else if (path === "/api/applications/onlyoffice/status") {
      payload = {ok:true,server_probe:{ok:true},public_url:"https://onlyoffice.example/"};
    } else if (path === "/api/applications/onlyoffice/create") {
      payload = {ok:true,path:String(requestBody.path||"Book.xlsx")};
    } else if (path === "/api/applications/onlyoffice/import-file") {
      payload = {ok:true,path:"private-workbook.xlsx",disposition:"managed"};
    } else if (path === "/api/applications/onlyoffice/import-chat-variables") {
      payload = {ok:true,schema:"mcel.navigation-export-receipt.v1",status:"completed",operation_id:String(requestBody.blob_id||""),path:"Chat variables-"+"a".repeat(32)+".xlsx"};
    } else if (path === "/api/applications/web-studio/projects") {
      payload = {ok:true,sites:[{id:"private-site",name:"private-site-name",kind:"static"}]};
    } else if (path === "/api/applications/web-studio/projects/create" || path === "/api/applications/web-studio/projects/open" || path === "/api/applications/web-studio/projects/save") {
      payload = {ok:true,site:{id:String(requestBody.site_id||"private-site"),name:"private-site-name",kind:"static"},revision:"a".repeat(64),html:"<p>private-site</p>",css:"",js:"",builder:"",runtime_js:""};
    } else if (path === "/api/applications/web-studio/projects/archive") {
      payload = {ok:true,archive:{site_id:String(requestBody.site_id||"private-site")}};
    } else if (path === "/api/applications/web-studio/projects/preview") {
      const token="b".repeat(48);
      payload = {ok:true,site:String(requestBody.site_id||"private-site"),revision:"a".repeat(64),mode:String(requestBody.mode||"draft"),token,digest:"c".repeat(64),origin:"http://"+token+".localhost:8765",expires_in:300};
    } else if (path === "/api/applications/web-studio/projects/runtime") {
      const project={site:{id:"private-site",name:"private-site-name",kind:"static"},revision:"a".repeat(64),html:"<p>private-site</p>",css:"",js:"",builder:"",runtime_js:""};
      payload = requestBody.operation ? {ok:true,project,receipt:{site_id:"private-site",operation:String(requestBody.operation),source:"backend",action:"configured",verified:false},runtime:{site_id:"private-site",revision:"a".repeat(64)}} : {ok:true,site_id:"private-site",revision:"a".repeat(64),studio_url:"",config:{},runtime_composition:{format:"legacy",runtimes:[]}};
    } else if (path === "/api/applications/web-studio/projects/publishing") {
      const project={site:{id:"private-site",name:"private-site-name",kind:"static"},revision:"a".repeat(64),html:"<p>private-site</p>",css:"",js:"",builder:"",runtime_js:""};
      payload = requestBody.operation==="publish" ? {ok:true,project,receipt:{site_id:"private-site",operation:"publish",action:"published",verified:false}} : {ok:true,site_id:"private-site",revision:"a".repeat(64),target:{lane:String(requestBody.lane||"local")},read_only:true,plan_id:"private-plan"};
    } else if (path === "/api/applications/web-studio/projects/ai/propose") {
      payload = {ok:true,site_id:"private-site",revision:"a".repeat(64),live_write:false,proposal_id:"d".repeat(32),terminal_state:"promotable_edit_artifact",model:"private-model",field:"html",before:"<p>private-site</p>",after:"<p>private-site-ai</p>",dry_run:true};
    } else if (path === "/api/applications/wallet/backend" || path === "/api/applications/wallet/portfolio" || path === "/api/applications/wallet/org") {
      payload = {ok:true,result:{credit_totals:[],native_totals:[],pending:null,coverage:"private-coverage",observed_at:0,rows:[],wallets:[],records:[],networks:[],localOrg:null,watches:[]}};
    } else if (path === "/api/applications/slh/identities") {
      payload = {schema:"mcel.slh.identities.v4b",state:"AVAILABLE",defaultDeviceId:"private-device",explanation:"private",identities:[{deviceId:"private-device",label:"private-identity",fingerprint:"a".repeat(64),defaultStatus:"DEFAULT"}]};
    } else if (path === "/api/applications/email") {
      payload = {ok:true,accounts:[],folders:[],messages:[],rows:[],done:true,result:{accounts:[],folders:[],messages:[{id:"private-message",sender:"private-sender",subject:"private-subject",snippet:"private-snippet",date:"2026-12-24",account:"private-account"}],available:1,total:1,page_size:25,truncated:false,observed_sources:["gofer"],senders:{"private-account":{email:"private@example.com",default_identity:true}}}};
    } else if (path.startsWith("/api/revision/")) {
      payload = {ok:true,projects:[{id:"private-project",name:"private-project-name",path:"/private/project",archived:false,locked:false,write_scope_admitted:true}],next_cursor:null,groups:[],operations:[],rows:[],items:[]};
    } else if (path === "/api/applications/editor/read") {
      payload = {ok:true,files:[{path:"private-file.txt",content:"# Private source"}]};
    } else if (path === "/api/applications/file-explorer/code-address") {
      const kind=String(requestBody.kind||"file");
      payload = {ok:true,root_id:String(requestBody.root_id||"workspace"),relative_path:String(requestBody.relative_path||""),kind,repository:{repo:"workspace"},file:kind==="directory"?null:String(requestBody.relative_path||"README.md")};
    } else if (path === "/api/applications/file-explorer/read") {
      payload = {ok:true,readable:true,content:"Project documentation"};
    } else if (path === "/api/applications/pantry/items") {
      payload = {ok:true,items:[{id:"item-1",title:"private-pantry-item",detail:"pantry",value:"3 count",quantity:3,unit:"count",expires:"",lowStock:false}]};
    } else if (path === "/api/applications/byzantine-scheduler/ledger") {
      payload = {ok:true,rows:[{id:"chat-1",title:"private-scheduler-chat",detail:"provisional",value:"paranoid",status:"suspect",source:"ledger",strength:"heuristic",scope:"turn"}]};
    } else if (path === "/api/applications/task/overview") {
      payload = {ok:true,processes:[{pid:123,name:"private-process-name",status:"running",created_at:"2026-10-31T12:00",memory_human:"34 MB",cmdline:"private-process-name --secret"}],
        connections:[{pid:123,process_name:"private-connection",status:"ESTABLISHED",local:"127.0.0.1:1",remote:"127.0.0.1:2"}],
        hardware:{summary:"private-hardware",updated_at:"2026-10-31T12:00",cpu:{available:true,overall_percent:12,per_core:[{index:0,label:"core-0",percent:12}]},gpu:{available:false,devices:[]}},
        server:{status:"private-server-status"}};
    } else if (path === "/api/applications/task/schedules") {
      payload = {ok:true,schedules:[{id:"schedule-1",action:"server_status",run_at:"2027-01-01T00:00",note:"private-schedule-note",revision:"rev-1"}]};
    } else if (path === "/api/applications/task/authority/session") {
      payload = {ok:true,csrf:"fake-csrf",expires_in:900};
    } else if (path === "/api/applications/task/action") {
      payload = {ok:true,action:requestBody.action,pid:requestBody.pid,verified_created_at:requestBody.expected_created_at,message:"private-operation"};
    } else if (path === "/api/applications/task/schedule/create") {
      payload = {ok:true,schedule:{id:"schedule-created",action:requestBody.action,run_at:requestBody.run_at,note:requestBody.note,revision:"rev-created"}};
    } else if (path === "/api/applications/task/schedule/delete") {
      payload = {ok:true,schedules:[]};
    } else if (path === "/api/applications/task/schedule/run") {
      payload = {ok:true,action:requestBody.expected_action,schedule_revision:requestBody.expected_revision,manual_invocation:true,outcome:"private-operation"};
    } else if (path === "/api/applications/task/ai") {
      payload = {ok:true,content:"private-ai-brief"};
    }
    return new Response(JSON.stringify(payload),{status:200,headers:{"Content-Type":"application/json"}});
  };
})();
"""
    enable_source = r"""
(() => {
  "use strict";
  const boot = window.__mcelDevLoopBoot;
  const plugins = window.MCELDiagnosticPlugins;
  if (!boot || !plugins) return;
  try { plugins.configure("mcel-hover-pointer", {scope:"#mcel-workbench, #mcel-onlyoffice-root"}); } catch (_) {}
  boot.parityEnableRequestedAtMs = performance.now();
  Promise.resolve(plugins.enable("mcel-app-parity"))
    .then(()=>{boot.parityEnabledAtMs=performance.now();})
    .catch((error)=>{boot.parityEnableError=String(error?.message||error);});
  let hoverRequested=false;
  const enableHover=()=>{
    if(hoverRequested || !document.querySelector("#mcel-workbench, #mcel-onlyoffice-root")) return;
    hoverRequested=true; boot.hoverEnableRequestedAtMs=performance.now();
    Promise.resolve(plugins.enable("mcel-hover-pointer"))
      .then(()=>{boot.hoverEnabledAtMs=performance.now();})
      .catch((error)=>{boot.hoverEnableError=String(error?.message||error);});
  };
  const timer=setInterval(()=>{enableHover();if(hoverRequested)clearInterval(timer);},5);
  document.addEventListener("DOMContentLoaded",enableHover,{once:true});
  enableHover();
})();
"""
    return "\n".join((boot_source, diagnostic_source, parity_source, enable_source))


_SEMANTIC_SNAPSHOT_SCRIPT = r"""
([intentId, surfaceText]) => {
  const root = document.querySelector("#mcel-workbench") || document.querySelector("#mcel-onlyoffice-root");
  const isVisible = (el) => { if(!el) return false; const cs=getComputedStyle(el); const r=el.getBoundingClientRect();
    return cs.display!=="none" && cs.visibility!=="hidden" && r.width>0 && r.height>0; };
  const describe = (el) => { if(!el) return null; const cs=getComputedStyle(el); const r=el.getBoundingClientRect();
    return {visible:isVisible(el),rect:{left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height},
      computedStyle:{display:cs.display,visibility:cs.visibility,overflowX:cs.overflowX,overflowY:cs.overflowY,backgroundColor:cs.backgroundColor,color:cs.color}}; };
  const regions=[...document.querySelectorAll("[data-mcel-region]")].map(el=>({id:el.getAttribute("data-mcel-region")||"",visible:isVisible(el)}));
  const controls=[...document.querySelectorAll("[data-intent]")].map(el=>({intent:el.getAttribute("data-intent")||"",visible:isVisible(el)}));
  const target=document.querySelector(`[data-intent="${intentId}"]`);
  const ancestorChain=[]; let el=target;
  while(el && ancestorChain.length<6){const cs=getComputedStyle(el);ancestorChain.push({tag:el.tagName,region:el.getAttribute?.("data-mcel-region")||"",display:cs.display,visibility:cs.visibility});el=el.parentElement;}
  const trace=window.MCELAppParityTrace?.exportTrace?.() || null;
  let hover=null;
  try{const h=window.MCELDiagnosticPlugins?.exportHoverTrace?.();if(h)hover={recording:h.recording===true,scope:h.scope||"",eventCounts:h.summary?.eventCounts||{},eventCount:Array.isArray(h.events)?h.events.length:0};}catch(error){hover={error:String(error?.message||error)};}
  return {
    appId: window.__mcelWorkbench?.appId || "",
    statusText: document.querySelector("#mcel-workbench-status")?.textContent?.trim() || "",
    rootPresent: !!root,
    regions,
    visibleRegionIds: regions.filter(r=>r.visible).map(r=>r.id),
    intentControls:{declared:controls.length,visible:controls.filter(c=>c.visible).length,hidden:controls.filter(c=>!c.visible).length,
      target:{intent:intentId,present:!!target,visible:isVisible(target),ancestorChain}},
    surfaceTextPresent: (document.body?.innerText || "").includes(surfaceText),
    rootBox: describe(root),
    horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    plugins:(window.MCELDiagnosticPlugins?.list?.()||[]).map(p=>({id:p.id,enabled:p.enabled===true})),
    parityStatus: window.MCELAppParityTrace?.status?.() || null,
    parityIdentity: trace?.identity || null,
    parityEvents: trace?.events || [],
    parityEventCount: Array.isArray(trace?.events) ? trace.events.length : 0,
    traceJson: JSON.stringify(trace || {}),
    hover,
    findings:(window.MCELDiagnosticPlugins?.findings?.()||[]).slice(-20).map(f=>({pluginId:f.pluginId||"",code:f.code||"",severity:f.severity||""})),
    boot: window.__mcelDevLoopBoot || null,
    fetchRequests: window.__mcelDevLoopFetchRequests || []
  };
}
"""


def _run_semantic_browser_scenario(
    repo: Path,
    *,
    app_id: str,
    scenario: str,
    headed: bool = False,
) -> dict[str, Any]:
    spec = SEMANTIC_SCENARIOS[(app_id, scenario)]
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise BrowserUnavailable(f"Playwright Python package is unavailable: {exc}") from exc
    try:
        if str(spec["hostKind"]) == "document":
            from main_computer.mcel_document_candidate_host import render_document_candidate

            html = render_document_candidate(repo)
        elif str(spec["hostKind"]) == "onlyoffice":
            from main_computer.mcel_onlyoffice_application import render_onlyoffice_page

            html = render_onlyoffice_page(repo)
        elif str(spec["hostKind"]) == "web-studio":
            from main_computer.mcel_web_studio_application import render_web_studio_page

            html = render_web_studio_page(repo)
        elif str(spec["hostKind"]) == "wallet":
            from main_computer.mcel_wallet_application import render_wallet_page

            html = render_wallet_page(repo)
        elif str(spec["hostKind"]) == "email":
            from main_computer.mcel_email_application import render_email_page

            html = render_email_page(repo)
        elif str(spec["hostKind"]) == "revision-control":
            from main_computer.mcel_revision_control_application import render_revision_control_page

            html = render_revision_control_page(repo)
        elif str(spec["hostKind"]) == "slh":
            from main_computer.mcel_slh_application import render_slh_page

            html = render_slh_page(repo=repo)
        else:
            from main_computer.mcel_semantic_other_apps_host import render_semantic_page

            html = render_semantic_page(str(spec["hostKind"]))
        init_script = _semantic_init_script(repo)
    except Exception as exc:
        return {
            "browser": {"engine": "playwright-chromium", "headless": not headed},
            "claims": [
                make_claim("browser.chromium-launched", "SMOKE",
                           {"reason": "Semantic page could not be rendered before browser launch."},
                           where="main_computer/mcel_semantic_other_apps_host.py"),
                make_claim("browser.page-ready", "FAIL",
                           {"error": f"{type(exc).__name__}: {exc}"},
                           where="main_computer/mcel_semantic_other_apps_host.py"),
                *[
                    make_claim(claim_id, "SMOKE",
                               {"reason": "Semantic page render failed before the scenario could run."},
                               where=f"mcel_apps/{app_id}/")
                    for claim_id in SEMANTIC_BROWSER_CLAIM_IDS[2:]
                ],
            ],
            "trace": {},
        }

    page_errors: list[str] = []
    console_errors: list[str] = []
    external_requests: list[str] = []
    with sync_playwright() as playwright:
        launch_attempts: list[dict[str, Any]] = [{"headless": not headed}]
        executable = (
            os.environ.get("MCEL_CHROMIUM_EXECUTABLE")
            or os.environ.get("CHROMIUM_EXECUTABLE")
            or shutil.which("chromium")
            or shutil.which("chromium-browser")
            or shutil.which("google-chrome")
            or shutil.which("msedge")
        )
        if executable:
            launch_attempts.append({"headless": not headed, "executable_path": executable,
                "args": ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage",
                         "--no-proxy-server", "--proxy-bypass-list=*"]})
        browser = None
        launch_errors: list[str] = []
        for launch_options in launch_attempts:
            try:
                browser = playwright.chromium.launch(**launch_options)
                break
            except PlaywrightError as exc:
                launch_errors.append(str(exc)[:1000])
        if browser is None:
            raise BrowserUnavailable(
                "Playwright Chromium is unavailable. Run: python -m playwright install chromium. "
                + " | ".join(launch_errors[-2:])
            )
        browser_meta = {"engine": "playwright-chromium", "version": browser.version, "headless": not headed}
        snapshot: dict[str, Any] = {}
        page_error: str | None = None
        app_url = f"http://127.0.0.1:8765/applications/{app_id}" + ("" if app_id in {"document", "web-studio", "email", "wallet", "revision-control", "slh"} else "?mcel_trace=1")
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            def route_handler(route: Any) -> None:
                url = route.request.url
                if url.startswith(f"http://127.0.0.1:8765/applications/{app_id}"):
                    route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
                elif url.startswith(("http://", "https://")):
                    # Isolated preview iframe origin is an explicit boundary:
                    # aborted, recorded separately, not a live effect.
                    if ".localhost:" not in url:
                        external_requests.append(url.split("?", 1)[0])
                    route.abort()
                else:
                    route.continue_()
            context.route("**/*", route_handler)
            page = context.new_page()
            page.on("pageerror", lambda exc: page_errors.append(str(exc)[:1000]))
            page.on("console", lambda msg: console_errors.append(msg.text[:1000]) if msg.type == "error" else None)
            page.add_init_script(init_script)
            try:
                page.goto(app_url, wait_until="domcontentloaded", timeout=30_000)
                activation_intent = spec.get("activationIntentId", spec["intentId"])
                if str(spec.get("manualAction") or "").startswith(("pantry-","byzantine-act-","document-","onlyoffice-")) or spec.get("manualAction") in {"byzantine-list-chats","byzantine-list-obligations","byzantine-list-findings","byzantine-list-remedies"}:
                    page.wait_for_timeout(500)
                else:
                  page.wait_for_function(
                    """([appId, intentId]) => window.__mcelWorkbench?.appId === appId &&
                      (window.MCELAppParityTrace?.exportTrace?.().events || []).some(
                        e => e.kind === 'intent' && e.intent === intentId &&
                             e.phase === 'settled' && e.disposition === 'completed')""",
                    arg=[app_id, activation_intent],
                    timeout=30_000,
                  )
                if spec.get("intentClass") == "manual":
                    settled_before = page.evaluate(
                        """(intentId) => (window.MCELAppParityTrace?.exportTrace?.().events || [])
                          .filter(e => e.kind === 'intent' && e.intent === intentId &&
                                       e.phase === 'settled' && e.disposition === 'completed').length""",
                        spec["intentId"],
                    )
                    action = spec.get("manualAction")
                    if action == "email-load-mailbox":
                        page.get_by_text("private@example.com").first.click()
                        page.wait_for_timeout(800)
                    elif action.startswith("web-studio-"):
                        page.wait_for_timeout(800)
                        page.on("dialog", lambda dialog: dialog.accept())
                        want = "management" if action in {"web-studio-create-site", "web-studio-archive-site"} else "projects"
                        page.evaluate("""(want) => { document.querySelectorAll('details').forEach(d=>d.open=true);
                          for (const b of document.querySelectorAll('button')) { if (b.textContent.trim().toLowerCase().includes(want)) { b.click(); break; } } }""", want)
                        page.wait_for_timeout(600)
                        if action == "web-studio-create-site":
                            form = page.locator('form[data-intent="intent:create-site"]')
                            form.locator('input').nth(0).fill("created-site")
                            form.locator('input').nth(1).fill("Created Site")
                            form.locator('button[type="submit"]').click()
                        else:
                            page.get_by_text('private-site-name').first.click()
                            page.wait_for_timeout(600)
                            page.locator('button[data-intent="intent:open-site"]').first.click()
                            page.wait_for_timeout(800)
                            if action == "web-studio-open-file":
                                form = page.locator('form[data-intent="intent:open-file"]')
                                form.locator('select').first.select_option("css")
                                form.locator('button[type="submit"]').click()
                            elif action == "web-studio-save-file":
                                form = page.locator('form[data-intent="intent:save-file"]')
                                form.locator('textarea').first.fill("<p>private-site-edited</p>")
                                form.locator('button[type="submit"]').click()
                            elif action == "web-studio-open-preview":
                                page.evaluate("""() => { for (const b of document.querySelectorAll('button')) { if (b.textContent.trim().toLowerCase().includes('preview')) { b.click(); break; } } }""")
                                page.wait_for_timeout(600)
                                form = page.locator('form[data-intent="intent:open-preview"]')
                                form.locator('button[type="submit"]').click()
                            elif action == "web-studio-inspect-runtime":
                                page.evaluate("""() => { for (const b of document.querySelectorAll('button')) { if (b.textContent.trim().toLowerCase().includes('backend')) { b.click(); break; } } }""")
                                page.wait_for_timeout(600)
                                page.locator('button[data-intent="intent:inspect-runtime"]').first.click()
                            elif action in {"web-studio-inspect-publishing", "web-studio-plan-publishing"}:
                                page.evaluate("""() => { for (const b of document.querySelectorAll('button')) { if (b.textContent.trim().toLowerCase().includes('publishing')) { b.click(); break; } } }""")
                                page.wait_for_timeout(600)
                                if action == "web-studio-inspect-publishing":
                                    page.locator('button[data-intent="intent:inspect-publishing"]').first.click()
                                else:
                                    form = page.locator('form[data-intent="intent:plan-publishing"]')
                                    form.locator('button[type="submit"]').click()
                            elif action in {"web-studio-propose-ai", "web-studio-stage-ai"}:
                                page.evaluate("""() => { for (const b of document.querySelectorAll('button')) { if (b.textContent.trim().toLowerCase().includes('ai') && b.textContent.trim().length < 30) { b.click(); break; } } }""")
                                page.wait_for_timeout(600)
                                form = page.locator('form[data-intent="intent:propose-ai"]')
                                form.locator('textarea, input').first.fill("Improve heading")
                                form.locator('button[type="submit"]').click()
                                page.wait_for_timeout(1000)
                                if action == "web-studio-stage-ai":
                                    page.locator('button[data-intent="intent:stage-ai"]').first.click()
                            elif action == "web-studio-close-preview":
                                page.evaluate("""() => { for (const b of document.querySelectorAll('button')) { if (b.textContent.trim().toLowerCase().includes('preview')) { b.click(); break; } } }""")
                                page.wait_for_timeout(600)
                                page.locator('form[data-intent="intent:open-preview"] button[type="submit"]').click()
                                page.wait_for_timeout(1000)
                                page.locator('button[data-intent="intent:close-preview"]').first.click()
                            elif action == "web-studio-discard-draft":
                                page.locator('button[data-intent="intent:discard-draft"]').first.click()
                            elif action == "web-studio-configure-backend":
                                page.evaluate("""() => { for (const b of document.querySelectorAll('button')) { if (b.textContent.trim().toLowerCase().includes('backend')) { b.click(); break; } } }""")
                                page.wait_for_timeout(600)
                                form = page.locator('form[data-intent="intent:configure-backend"]')
                                form.locator('textarea, input').first.fill("{}")
                                form.locator('button[type="submit"]').click()
                            elif action == "web-studio-publish-site":
                                page.evaluate("""() => { for (const b of document.querySelectorAll('button')) { if (b.textContent.trim().toLowerCase().includes('publishing')) { b.click(); break; } } }""")
                                page.wait_for_timeout(600)
                                page.locator('form[data-intent="intent:plan-publishing"] button[type="submit"]').click()
                                page.wait_for_timeout(1000)
                                page.locator('form[data-intent="intent:publish-site"] button[type="submit"]').click()
                            elif action == "email-refresh":
                                page.locator('button[data-intent="intent:refresh"]').first.click()
                            elif action == "web-studio-archive-site":
                                page.evaluate("""() => { for (const b of document.querySelectorAll('button')) { if (b.textContent.trim().toLowerCase().includes('management')) { b.click(); break; } } }""")
                                page.wait_for_timeout(600)
                                page.locator('button[data-intent="intent:archive-site"]').first.click()
                    elif action.startswith("onlyoffice-"):
                        page.wait_for_timeout(1000)
                        page.on("dialog", lambda dialog: dialog.accept())
                        page.evaluate("() => document.querySelectorAll('details').forEach(d=>d.open=true)")
                        page.wait_for_timeout(400)
                        if action in {"onlyoffice-create-workbook","onlyoffice-import-file","onlyoffice-import-chat-variables"}:
                            form = page.locator(f'form[data-intent="{spec["intentId"]}"]')
                            if action == "onlyoffice-create-workbook":
                                form.locator('input[name="name"]').fill("Created.xlsx")
                            elif action == "onlyoffice-import-file":
                                form.locator('input[name="root"]').fill("workspace")
                                form.locator('input[name="path"]').fill("private-workbook.xlsx")
                            else:
                                form.locator('input[name="blob"]').fill("a" * 32)
                            form.locator('button[type="submit"]').click()
                        else:
                            page.locator(f'button[data-intent="{spec["intentId"]}"]').first.click()
                    elif action.startswith("document-"):
                        page.wait_for_timeout(800)
                        page.on("dialog", lambda dialog: dialog.accept())
                        if action in {"document-open-document"}:
                            page.locator('button[data-intent="intent:list-documents"]').first.click()
                            page.wait_for_timeout(800)
                            page.locator('[data-record-key="private-document.md"] button').first.click()
                            page.wait_for_timeout(400)
                        elif action not in {"document-list-documents","document-open-scratchpad","document-new-document"} and not action.startswith("document-editor-revision-") and action != "document-lock-selection":
                            page.locator('button[data-intent="intent:open-scratchpad"]').first.click()
                            page.wait_for_timeout(800)
                        if action == "document-new-document":
                            page.locator('button', has_text='New Document').first.click()
                            page.wait_for_timeout(600)
                            page.locator('dialog[data-document-new-dialog] button[type="submit"]').click()
                        elif action.startswith("document-editor-revision-"):
                            page.locator('button[data-intent="intent:list-documents"]').first.click()
                            page.wait_for_timeout(800)
                            page.locator('[data-record-key="private-document.md"] button').first.click()
                            page.wait_for_timeout(400)
                            page.locator('button[data-intent="intent:open-document"]').first.click()
                            page.wait_for_timeout(1000)
                            if action in {"document-editor-revision-checkpoint","document-editor-revision-copy"}:
                                page.locator('button[data-intent="intent:save-candidate-draft"]').first.click()
                                page.wait_for_timeout(1000)
                            page.evaluate("() => document.querySelectorAll('details').forEach(d=>d.open=true)")
                            page.wait_for_timeout(400)
                            if action == "document-editor-revision-copy":
                                form = page.locator('form[data-intent="intent:editor-revision-copy"]')
                                form.locator('input[name="revision"]').fill("a" * 40)
                                form.locator('button[type="submit"]').click()
                            else:
                                page.locator(f'button[data-intent="{spec["intentId"]}"]').first.click()
                        elif action == "document-lock-selection":
                            page.locator('button[data-intent="intent:list-documents"]').first.click()
                            page.wait_for_timeout(800)
                            page.locator('[data-record-key="private-document.md"] button').first.click()
                            page.wait_for_timeout(400)
                            page.locator('button[data-intent="intent:open-document"]').first.click()
                            page.wait_for_timeout(1000)
                            page.evaluate("""() => { const root=document.querySelector('[data-mcel-node="surface-node:document.draft"]'); const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT); let node; while(node=walker.nextNode()){ if(node.textContent.includes('private-document-title')) break; } const range=document.createRange(); range.selectNodeContents(node.parentElement); const sel=getSelection(); sel.removeAllRanges(); sel.addRange(range); document.querySelector('button[data-intent="intent:lock-selection"]').click(); }""")
                            page.wait_for_timeout(400)
                        elif action in {"document-request-ai-proposal","document-apply-ai-proposal"}:
                            page.locator('button[data-intent="intent:lock-document"]').first.click()
                            page.wait_for_timeout(600)
                            form = page.locator('form[data-intent="intent:request-ai-proposal"]')
                            form.locator('input[name="instruction"], textarea[name="instruction"]').first.fill("Improve")
                            form.locator('button[type="submit"]').click()
                            if action == "document-apply-ai-proposal":
                                page.wait_for_timeout(1000)
                                page.locator('button[data-intent="intent:apply-ai-proposal"]').first.click()
                        else:
                            page.locator(f'button[data-intent="{spec["intentId"]}"]').first.click()
                    elif action.startswith("code-editor-") and action != "code-editor-browse-directory":
                        page.evaluate(
                            """() => {
                              window.__mcelDevLoopFakeMonaco = {mounted:false,path:"",value:""};
                              window.MainComputerMonacoAdapter = {
                                load: async () => ({ok:true,externalOutcome:"fake-adapter",source:"mcel-dev-loop"}),
                                mount: async (opts={}) => {
                                  window.__mcelDevLoopFakeMonaco = {mounted:true,path:String(opts.path||""),value:String(opts.value||""),onChange:opts.onChange};
                                  if (opts.host) opts.host.textContent = String(opts.value || "");
                                  return {ok:true,externalOutcome:"mounted",source:"mcel-dev-loop-fake-monaco"};
                                },
                                setModel: (opts={}) => {
                                  window.__mcelDevLoopFakeMonaco = {mounted:true,path:String(opts.path||""),value:String(opts.value||""),onChange:opts.onChange};
                                  return {ok:true};
                                },
                                getValue: () => window.__mcelDevLoopFakeMonaco?.value || "",
                                layout: () => ({ok:true}),
                                inspect: () => ({mounted:window.__mcelDevLoopFakeMonaco?.mounted===true,
                                                 path:window.__mcelDevLoopFakeMonaco?.path||"",readOnly:false}),
                                dispose: () => { window.__mcelDevLoopFakeMonaco.mounted=false; return {ok:true}; },
                                normalizeLanguage: () => "plaintext",
                              };
                            }"""
                        )
                        page.locator('[data-record-key="private-file.txt"] button').first.click()
                        if action != "code-editor-open-source":
                            page.wait_for_timeout(1000)
                            page.on("dialog", lambda dialog: dialog.accept())
                        if action == "code-editor-save-source":
                            page.evaluate("""() => { const f=window.__mcelDevLoopFakeMonaco; f.value='# Private source edited'; f.onChange?.(f.value); }""")
                            page.wait_for_timeout(400)
                            page.locator('button', has_text='Save source').first.click()
                        elif action in {"code-editor-prepare-reviewed-change","code-editor-apply-reviewed-change"}:
                            page.evaluate("""() => { const f=window.__mcelDevLoopFakeMonaco; f.value='# Private source edited'; f.onChange?.(f.value); }""")
                            page.wait_for_timeout(400)
                            page.locator('button[data-intent="intent:prepare-reviewed-change"]').first.click()
                            if action == "code-editor-prepare-reviewed-change":
                                page.wait_for_timeout(800)
                                toggle = page.locator("button", has_text="Review and apply document changes")
                                if toggle.count():
                                    toggle.first.click()
                                    page.wait_for_timeout(400)
                            if action == "code-editor-apply-reviewed-change":
                                page.wait_for_timeout(1000)
                                page.locator('button[data-intent="intent:apply-reviewed-change"]').first.click()
                        elif action == "code-editor-preview-aider-plan":
                            form = page.locator('form[data-intent="intent:preview-aider-plan"]')
                            form.locator('input[name="instruction"]').fill("Improve")
                            form.locator('button[type="submit"]').click()
                        elif action == "code-editor-run-aider":
                            form = page.locator('form[data-intent="intent:run-aider"]')
                            form.locator('input[name="instruction"]').fill("Improve")
                            form.locator('input[name="files"]').fill("private-file.txt")
                            form.locator('button[type="submit"]').click()
                        elif action == "code-editor-load-aider-archive":
                            page.locator('button[data-intent="intent:aider-context"]').first.click()
                            page.wait_for_timeout(800)
                            form = page.locator('form[data-intent="intent:load-aider-archive"]')
                            form.locator('input[name="archiveId"]').fill("archive-1")
                            form.locator('button[type="submit"]').click()
                        elif action in {"code-editor-list-component-docs","code-editor-read-component-doc","code-editor-read-component-doc-viewport-config","code-editor-run-component-doc-script"}:
                            toggle = page.locator("button", has_text="Component documentation")
                            if toggle.count():
                                toggle.first.click()
                                page.wait_for_timeout(400)
                            if action == "code-editor-run-component-doc-script":
                                page.evaluate("""() => { window.McelSandboxedViewport={run:async script=>'private-sandbox-result'}; }""")
                                form = page.locator('form[data-intent="intent:run-component-doc-script"]')
                                form.locator('input[name="script"], textarea[name="script"]').first.fill("1+1")
                                form.locator('button[type="submit"]').click()
                            elif action == "code-editor-read-component-doc":
                                page.locator('button[data-intent="intent:list-component-docs"]').first.click()
                                page.wait_for_timeout(800)
                                page.locator('[data-record-key="doc-1"] button').first.click()
                                page.wait_for_timeout(400)
                                page.locator('button[data-intent="intent:read-component-doc"]').first.click()
                            else:
                                page.locator(f'button[data-intent="{spec["intentId"]}"]').first.click()
                        elif action.startswith("code-editor-check-studio") or action.startswith("code-editor-preview-studio") or action.startswith("code-editor-studio-"):
                            page.evaluate("""() => { const f=window.__mcelDevLoopFakeMonaco;
                              f.value='<div data-mc-component="code-workspace" data-mc-use-case="source-safe-code-editor"><span data-mc-field="workspace-title">Private</span><div data-mc-component="code-file" data-mc-file-path="private-file.txt"></div></div>';
                              f.onChange?.(f.value); }""")
                            page.wait_for_timeout(400)
                            toggle = page.locator("button", has_text="SCM component and route contracts")
                            if toggle.count():
                                toggle.first.click()
                                page.wait_for_timeout(400)
                            if spec["intentId"] != "intent:studio-runtime-mount":
                                page.locator('button[data-intent="intent:studio-runtime-mount"]').first.click()
                                page.wait_for_timeout(800)
                                prerequisite = {"intent:studio-runtime-commit": "intent:studio-runtime-stage",
                                                "intent:studio-runtime-route-leave": "intent:studio-runtime-route-enter"}.get(spec["intentId"])
                                if prerequisite:
                                    page.locator(f'button[data-intent="{prerequisite}"]').first.click()
                                    page.wait_for_timeout(800)
                            if spec["intentId"] in {"intent:studio-proof-inspect","intent:studio-proof-export","intent:studio-repair-packet"}:
                                page.locator('button[data-intent="intent:studio-proof-list"]').first.click()
                                page.wait_for_timeout(800)
                                page.evaluate("""() => { const rows=[...document.querySelectorAll('[data-record-key]')];
                                  const row=rows.find(r=>!['private-file.txt','src','doc-1'].includes(r.dataset.recordKey));
                                  row?.querySelector('button')?.click(); }""")
                                page.wait_for_timeout(400)
                                form = page.locator(f'form[data-intent="{spec["intentId"]}"]')
                                form.locator('button[type="submit"]').click()
                            else:
                                page.locator(f'button[data-intent="{spec["intentId"]}"]').first.click()
                        elif action in {"code-editor-inspect-scm-component-contract","code-editor-inspect-scm-route-contract"}:
                            toggle = page.locator("button", has_text="SCM component and route contracts")
                            if toggle.count():
                                toggle.first.click()
                                page.wait_for_timeout(400)
                            page.locator(f'button[data-intent="{spec["intentId"]}"]').first.click()
                        elif action != "code-editor-open-source":
                            page.locator(f'button[data-intent="{spec["intentId"]}"]').first.click()
                    elif action == "code-editor-browse-directory":
                        page.locator('[data-record-key="src"] button').first.click()
                    elif action in {"file-explorer-browse","file-explorer-enter-directory","file-explorer-search","file-explorer-open-with","file-explorer-open-repository"}:
                        page.locator('[data-record-key="workspace"] button').first.click()
                        page.wait_for_timeout(300)
                        page.locator('button[data-intent="intent:browse"]').first.click()
                        page.wait_for_timeout(500)
                        if action == "file-explorer-enter-directory":
                            form = page.locator('form[data-intent="intent:enter-directory"]')
                            form.locator('input[name="relativePath"]').fill("src")
                            form.locator('button[type="submit"]').click()
                        elif action == "file-explorer-search":
                            form = page.locator('form[data-intent="intent:search"]')
                            form.locator('input[name="query"]').fill("README")
                            form.locator('button[type="submit"]').click()
                        elif action == "file-explorer-open-with":
                            page.locator('[data-record-key="README.md"] button').first.click()
                            page.wait_for_timeout(300)
                            page.locator('button[data-intent="intent:open-with"]').first.click()
                        elif action == "file-explorer-open-repository":
                            form = page.locator('form[data-intent="intent:enter-directory"]')
                            form.locator('input[name="relativePath"]').fill("src")
                            form.locator('button[type="submit"]').click()
                            page.wait_for_timeout(500)
                            form = page.locator('form[data-intent="intent:open-repository"]')
                            form.locator('input[name="directory"]').fill("src")
                            form.locator('button[type="submit"]').click()
                    elif action == "file-explorer-preview-entry":
                        page.locator('[data-record-key="README.md"] button').first.click()
                        page.wait_for_timeout(300)
                        page.get_by_role("button", name="Preview Entry").click()
                    elif action.startswith("pantry-"):
                        page.on("dialog", lambda dialog: dialog.accept())
                        if action == "pantry-shopping-list":
                            page.get_by_role("button", name="Shopping", exact=True).first.click()
                            page.wait_for_timeout(300)
                        elif action == "pantry-expiring-items":
                            page.get_by_role("button", name="Expiring", exact=True).first.click()
                            page.wait_for_timeout(300)
                        elif action == "pantry-update-settings":
                            page.get_by_role("button", name="Settings", exact=True).first.click()
                            page.wait_for_timeout(300)
                        form = page.locator(f'form[data-intent="{spec["intentId"]}"]')
                        if action == "pantry-add-item":
                            form.locator('input[name="name"]').fill("Rice")
                            form.locator('input[name="expires"]').fill("2027-01-01")
                        elif action == "pantry-adjust-quantity":
                            form.locator('input[name="itemId"]').fill("item-1")
                            form.locator('input[name="delta"]').fill("-1")
                        form.locator('button[type="submit"]').click()
                    elif action.startswith("byzantine-act-"):
                        page.on("dialog", lambda dialog: dialog.accept())
                        view = "Policy" if action == "byzantine-act-update-policy" else "Remedies"
                        page.get_by_role("button", name=view, exact=True).first.click()
                        page.wait_for_timeout(300)
                        form = page.locator(f'form[data-intent="{spec["intentId"]}"]')
                        fills = {
                            "byzantine-act-mark-questionable": {"chatId":"chat-1","turnId":"t2","reason":"suspect"},
                            "byzantine-act-grant-consent": {"chatId":"chat-1","budgetMinor":"100","expiresTick":"10"},
                            "byzantine-act-validate-work": {"chatId":"chat-1","turnId":"t2"},
                            "byzantine-act-regenerate-work": {"chatId":"chat-1","turnId":"t2"},
                        }.get(action, {})
                        for field, value in fills.items():
                            form.locator(f'input[name="{field}"]').fill(value)
                        form.locator('button[type="submit"]').click()
                    elif action.startswith("byzantine-list-"):
                        view = action.removeprefix("byzantine-list-")
                        if view != "chats":
                            page.get_by_role("button", name=view.capitalize(), exact=True).first.click()
                            page.wait_for_timeout(300)
                        page.locator(f'form[data-intent="{spec["intentId"]}"] button[type="submit"]').click()
                    elif action.startswith("task-read-"):
                        view = {
                            "task-read-refresh-all": "All Processes",
                            "task-read-refresh-connections": "Connections",
                            "task-read-refresh-hardware": "CPU GPU",
                        }.get(action, "Operations")
                        page.get_by_role("button", name=view, exact=False).first.click()
                        page.wait_for_timeout(400)
                        pause = page.locator("button", has_text="Pause automatic refresh")
                        if pause.count():
                            pause.first.click()
                        if action == "task-read-server-status":
                            page.locator("button", has_text="Governed operations and server status").first.click()
                            page.wait_for_timeout(400)
                        elif action == "task-read-task-ai":
                            page.locator("button", has_text="AI operational analysis").first.click()
                            page.wait_for_timeout(400)
                        if action == "task-read-task-ai":
                            form = page.locator('form[data-intent="intent:task-ai"]')
                            form.locator('input[name="instruction"]').fill("Summarize")
                            form.locator('input[name="query"]').fill("private")
                            form.locator('button[type="submit"]').click()
                        elif action in {"task-read-list-schedules","task-read-server-status"}:
                            page.locator(f'button[data-intent="{spec["intentId"]}"]').first.click()
                        else:
                            form = page.locator(f'form[data-intent="{spec["intentId"]}"]')
                            form.locator('input[name="query"]').fill("private")
                            form.locator('button[type="submit"]').click()
                    elif action.startswith("task-op-"):
                        page.on("dialog", lambda dialog: dialog.accept())
                        pause = page.locator("button", has_text="Pause automatic refresh")
                        if pause.count():
                            pause.first.click()
                        if action in {"task-op-terminate-process", "task-op-kill-process"}:
                            page.locator("text=private-process-name").first.click()
                            page.wait_for_timeout(400)
                        if action != "task-op-kill-process":
                            page.get_by_role("button", name="Operations", exact=False).first.click()
                            page.wait_for_timeout(400)
                        if action in {"task-op-terminate-process","task-op-start-server","task-op-restart-server","task-op-shutdown-server"}:
                            page.locator("button", has_text="Governed operations and server status").first.click()
                            page.wait_for_timeout(400)
                        if action in {"task-op-delete-schedule","task-op-run-schedule"}:
                            page.locator('button[data-intent="intent:list-schedules"]').first.click()
                            page.wait_for_timeout(800)
                            page.locator('button[data-select-key="schedule-1"]').click()
                            page.wait_for_timeout(400)
                        if action == "task-op-create-schedule":
                            form = page.locator('form[data-intent="intent:create-schedule"]')
                            form.locator('input[name="action"]').fill("server_status")
                            form.locator('input[name="runAt"]').fill("2999-01-01T00:00")
                            form.locator('input[name="note"]').fill("private-operation")
                            form.locator('button[type="submit"]').click()
                        else:
                            page.locator(f'button[data-intent="{spec["intentId"]}"]').first.click()
                        if action in {"task-op-kill-process","task-op-delete-schedule","task-op-run-schedule"}:
                            page.wait_for_timeout(800)
                            if action == "task-op-kill-process":
                                page.get_by_role("button", name="Operations", exact=False).first.click()
                                page.wait_for_timeout(400)
                            page.locator("button", has_text="Governed operations and server status").first.click()
                            page.wait_for_timeout(400)
                    elif action == "task-manager-query-refresh":
                        page.locator('form[data-intent="intent:refresh"] input[name="query"]').fill("private-process")
                        page.locator('form[data-intent="intent:refresh"] button[type="submit"]').click()
                    else:
                        raise RuntimeError(f"Unknown manual action: {action}")
                    page.wait_for_function(
                        """([intentId, before]) => (window.MCELAppParityTrace?.exportTrace?.().events || [])
                          .filter(e => e.kind === 'intent' && e.intent === intentId &&
                                       e.phase === 'settled' && ['completed','recorded','command-returned','accepted-deferred'].includes(e.disposition)).length > before""",
                        arg=[spec["intentId"], settled_before],
                        timeout=30_000,
                    )
                page.wait_for_timeout(350)
                snapshot = page.evaluate(_SEMANTIC_SNAPSHOT_SCRIPT, [spec["intentId"], spec["surfaceText"]])
            except Exception as exc:
                page_error = f"{type(exc).__name__}: {exc}"
                try:
                    snapshot = page.evaluate(_SEMANTIC_SNAPSHOT_SCRIPT, [spec["intentId"], spec["surfaceText"]])
                except Exception:
                    snapshot = {}
            finally:
                context.close()
        finally:
            browser.close()

    boot = snapshot.get("boot") or {}
    plugin_enabled = {
        str(plugin.get("id")): plugin.get("enabled") is True
        for plugin in snapshot.get("plugins") or []
        if isinstance(plugin, Mapping)
    }
    assigned = boot.get("workbenchAssignedAtMs")
    parity_enabled = boot.get("parityEnabledAtMs")
    hover_enabled = boot.get("hoverEnabledAtMs")
    # Parity must be recording before activation or activation intents are
    # lost. Hover cannot record before its scope root mounts (enabling it
    # earlier leaves recording=false on the lifecycle-acid scope), so hover
    # is asserted as enabled on the mounted workbench root instead.
    enabled_before = bool(
        boot.get("phase") == "add_init_script"
        and plugin_enabled.get("mcel-app-parity")
        and plugin_enabled.get("mcel-hover-pointer")
        and isinstance(assigned, (int, float))
        and isinstance(parity_enabled, (int, float))
        and isinstance(hover_enabled, (int, float))
        and parity_enabled <= assigned
        and (snapshot.get("hover") or {}).get("recording") is True
        and (snapshot.get("hover") or {}).get("scope") in {"#mcel-workbench", "#mcel-workbench, #mcel-onlyoffice-root"}
    )
    parity_identity = snapshot.get("parityIdentity") or {}
    events = snapshot.get("parityEvents") or []
    intent_events = [e for e in events if e.get("kind") == "intent" and e.get("intent") == spec["intentId"]]
    backend_events = [e for e in events if str(e.get("kind") or "").startswith("backend-") and e.get("endpoint") == spec["endpoint"]]
    activation_pass = bool(
        any(e.get("phase") == "dispatch" for e in intent_events)
        and any(e.get("phase") == "settled" and e.get("disposition") in {"completed","recorded","command-returned","accepted-deferred"} for e in intent_events)
        and any(e.get("kind") == "backend-response" and e.get("outcome") == "http-ok" for e in backend_events)
    )
    regions = snapshot.get("regions") or []
    visible_regions = snapshot.get("visibleRegionIds") or []
    root_box = snapshot.get("rootBox") or {}
    root_rect = root_box.get("rect") or {}
    root_style = root_box.get("computedStyle") or {}
    style_pass = bool(
        root_box.get("visible") is True
        and float(root_rect.get("width") or 0) > 0
        and float(root_rect.get("height") or 0) > 0
        and root_style.get("display") != "none"
        and root_style.get("visibility") != "hidden"
        and snapshot.get("horizontalOverflow") is False
    )
    fetch_requests = snapshot.get("fetchRequests") or []
    trace_json = str(snapshot.get("traceJson") or "")
    claims = [
        make_claim("browser.chromium-launched", "PASS", browser_meta, where="main_computer/mcel_dev_loop.py"),
        make_claim("browser.page-ready",
                   "PASS" if page_error is None and snapshot.get("appId") == app_id and spec["readyText"] in str(snapshot.get("statusText") or "") else "FAIL",
                   {"appId": snapshot.get("appId"), "statusText": snapshot.get("statusText"), "error": page_error},
                   where=f"mcel_apps/{app_id}/"),
        make_claim("browser.harness-init",
                   "PASS" if boot.get("phase") == "add_init_script" else "FAIL",
                   {"boot": boot, "url": app_url}, where="main_computer/mcel_dev_loop.py"),
        make_claim("plugins.enabled-before-activation",
                   "PASS" if enabled_before else "FAIL",
                   {"activationTimestampProxy": "window.__mcelWorkbench assignment", "boot": boot, "pluginEnabled": plugin_enabled},
                   where="main_computer/web/applications/scripts/mcel-diagnostic-plugins.js"),
        make_claim("plugins.parity-identity",
                   "PASS" if parity_identity.get("app") == app_id and parity_identity.get("variant") == "semantic" else "FAIL",
                   {"expectedApp": app_id, "parityIdentity": parity_identity, "parityStatus": snapshot.get("parityStatus")},
                   where="main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"),
        make_claim("plugins.regions-visible",
                   "PASS" if regions and visible_regions else "FAIL",
                   {"regionCount": len(regions), "visibleRegionCount": len(visible_regions), "visibleRegionIds": visible_regions},
                   where=f"mcel_apps/{app_id}/application.html"),
        make_claim("scenario.intent",
                   "PASS" if activation_pass else "FAIL",
                   {"intentId": spec["intentId"], "intentClass": spec.get("intentClass", "activation"),
                    "adapterBoundary": spec.get("adapterBoundary"), "intentEvents": intent_events, "backendEvents": backend_events},
                   where=f"mcel_apps/{app_id}/application.js"),
        make_claim("scenario.surface",
                   "PASS" if snapshot.get("surfaceTextPresent") is True else "FAIL",
                   {"surfaceTextPresent": snapshot.get("surfaceTextPresent"), "intentControls": snapshot.get("intentControls")},
                   where=f"mcel_apps/{app_id}/application.html"),
        make_claim("scenario.style-geometry",
                   "PASS" if style_pass else "FAIL",
                   {"rootBox": root_box, "horizontalOverflow": snapshot.get("horizontalOverflow")},
                   where=f"mcel_apps/{app_id}/application.html"),
        make_claim("browser.console-errors",
                   "PASS" if not console_errors and not page_errors else "FAIL",
                   {"consoleErrors": console_errors, "pageErrors": page_errors},
                   where=f"mcel_apps/{app_id}/"),
        make_claim("network.no-live-effects",
                   "PASS" if not external_requests and fetch_requests else "FAIL",
                   {"externalRequests": external_requests, "fakeCapabilityRequests": fetch_requests},
                   where="main_computer/mcel_dev_loop.py"),
        make_claim("trace.recorded",
                   "PASS" if int(snapshot.get("parityEventCount") or 0) > 0 and (snapshot.get("hover") or {}).get("recording") is True else "FAIL",
                   {"parityEventCount": snapshot.get("parityEventCount"), "hover": snapshot.get("hover"), "findings": snapshot.get("findings")},
                   where="main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"),
        make_claim("trace.redaction",
                   "PASS" if str(spec["surfaceText"]) not in trace_json else "FAIL",
                   {"surfaceTextInTrace": str(spec["surfaceText"]) in trace_json},
                   where="main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js"),
    ]
    return {
        "browser": browser_meta,
        "claims": claims,
        "trace": {
            "parityIdentity": parity_identity,
            "parityEventCount": snapshot.get("parityEventCount"),
            "intentEvents": intent_events,
            "backendEvents": backend_events,
            "intentControls": snapshot.get("intentControls"),
            "hover": snapshot.get("hover"),
            "findings": snapshot.get("findings"),
        },
    }


BrowserRunner = Callable[..., Mapping[str, Any]]


def run_dev_loop(
    *,
    repo: Path,
    app_id: str = "calculator",
    scenario: str = "mode-switch",
    headed: bool = False,
    playwright_available: bool | None = None,
    browser_runner: BrowserRunner | None = None,
) -> dict[str, Any]:
    """Run the backend dev-loop ledger for one supported scenario."""

    started = time.monotonic()
    repo = Path(repo).resolve()
    app_id = app_id.strip()
    scenario = scenario.strip()
    claims: list[dict[str, Any]] = []
    package_record: dict[str, Any] | None = None
    browser_meta: dict[str, Any] = {"engine": "playwright-chromium", "headless": not headed}
    trace: dict[str, Any] = {}

    _log("dev-loop-start", "running", repo, started)
    supported = (app_id, scenario) in SUPPORTED_SCENARIOS
    claims.append(
        make_claim(
            "scenario.supported",
            "PASS" if supported else "FAIL",
            {
                "appId": app_id,
                "scenario": scenario,
                "supportedScenarios": [
                    {"appId": supported_app, "scenario": supported_scenario}
                    for supported_app, supported_scenario in sorted(SUPPORTED_SCENARIOS)
                ],
            },
            where="main_computer/mcel_dev_loop.py",
        )
    )
    claims.append(
        make_claim(
            "environment.repo-root",
            "PASS" if repo.is_dir() else "FAIL",
            {"repoRoot": str(repo)},
            where=str(repo),
        )
    )
    if not supported or not repo.is_dir():
        status = _status_from_claims(claims)
        _log("dev-loop-complete", status, repo, started)
        return _report(
            repo=repo,
            app_id=app_id,
            scenario=scenario,
            claims=claims,
            package_record=None,
            browser_meta=browser_meta,
            trace=trace,
        )

    node = resolve_node_executable()
    claims.append(
        make_claim(
            "environment.node",
            "PASS" if node else "SMOKE",
            {"nodeExecutable": node, "reason": None if node else "Node executable was not resolved."},
            where="main_computer/mcel_node_runtime.py",
        )
    )
    has_playwright = _playwright_available() if playwright_available is None else playwright_available
    claims.append(
        make_claim(
            "environment.playwright-python",
            "PASS" if has_playwright else "SMOKE",
            {
                "available": has_playwright,
                "installHint": None if has_playwright else PLAYWRIGHT_INSTALL_HINT,
            },
            where="main_computer/mcel_dev_loop.py",
        )
    )
    _log("environment-checked", _status_from_claims(claims), repo, started)

    package_claims, package_record = _package_claims(repo, app_id)
    claims.extend(package_claims)
    if (app_id, scenario) in SEMANTIC_SCENARIOS:
        claims.append(_semantic_declared_intent_claim(repo, app_id, scenario))
    else:
        claims.append(_calculator_declared_intent_claim(repo))
    claims.append(_plugin_asset_claim(repo))
    _log("package-and-plugin-checked", _status_from_claims(claims), repo / "mcel_apps" / app_id, started)

    browser_claim_ids = (
        SEMANTIC_BROWSER_CLAIM_IDS
        if (app_id, scenario) in SEMANTIC_SCENARIOS
        else BROWSER_CLAIM_IDS
    )
    static_failed = any(claim["status"] == "FAIL" for claim in claims)
    if static_failed:
        claims.extend(
            _browser_smoke_claims(
                "Static environment/package/plugin gate failed before browser scenario.",
                where="main_computer/mcel_dev_loop.py",
                claim_ids=browser_claim_ids,
            )
        )
    elif not has_playwright:
        claims.extend(
            _browser_smoke_claims(
                "Playwright Python package is unavailable in this environment.",
                where="main_computer/mcel_dev_loop.py",
                claim_ids=browser_claim_ids,
            )
        )
    else:
        try:
            if browser_runner is not None:
                browser_result = browser_runner(repo, headed=headed)
            elif (app_id, scenario) in SEMANTIC_SCENARIOS:
                browser_result = _run_semantic_browser_scenario(
                    repo, app_id=app_id, scenario=scenario, headed=headed
                )
            else:
                browser_result = _run_calculator_browser_scenario(repo, headed=headed)
        except BrowserUnavailable as exc:
            claims.extend(
                _browser_smoke_claims(
                    str(exc), where="main_computer/mcel_dev_loop.py", claim_ids=browser_claim_ids
                )
            )
        except Exception as exc:
            claims.append(
                make_claim(
                    "browser.scenario-executed",
                    "FAIL",
                    {"error": f"{type(exc).__name__}: {exc}"},
                    where="main_computer/mcel_dev_loop.py",
                )
            )
            claims.extend(
                _browser_smoke_claims(
                    "Browser scenario raised before a complete claim ledger was produced.",
                    where="main_computer/mcel_dev_loop.py",
                    claim_ids=browser_claim_ids,
                )
            )
        else:
            browser_meta = dict(browser_result.get("browser") or browser_meta)
            trace = dict(browser_result.get("trace") or {})
            claims.extend(dict(claim) for claim in browser_result.get("claims") or [])

    status = _status_from_claims(claims)
    _log("dev-loop-complete", status, repo, started)
    return _report(
        repo=repo,
        app_id=app_id,
        scenario=scenario,
        claims=claims,
        package_record=package_record,
        browser_meta=browser_meta,
        trace=trace,
    )


def _report(
    *,
    repo: Path,
    app_id: str,
    scenario: str,
    claims: Sequence[Mapping[str, Any]],
    package_record: Mapping[str, Any] | None,
    browser_meta: Mapping[str, Any],
    trace: Mapping[str, Any],
) -> dict[str, Any]:
    status = _status_from_claims(claims)
    counts = {
        claim_status: sum(1 for claim in claims if claim.get("status") == claim_status)
        for claim_status in ("PASS", "FAIL", "SMOKE")
    }
    return {
        "schema": REPORT_SCHEMA,
        "runner": RUNNER_VERSION,
        "generatedAt": _utc_now(),
        "status": status,
        "ok": status == "pass",
        "exitCode": exit_code_for_status(status),
        "appId": app_id,
        "scenario": scenario,
        "repoRoot": str(repo),
        "package": package_record,
        "browser": dict(browser_meta),
        "claimCounts": counts,
        "claims": [dict(claim) for claim in claims],
        "trace": dict(trace),
        "proofBoundary": (
            "Backend dev-loop scenario evidence only. SMOKE is unproven, FAIL names a broken "
            "claim, and PASS does not by itself certify semantic-runtime-proven status."
        ),
    }


def _render_human(report: Mapping[str, Any]) -> str:
    lines = [
        RUNNER_VERSION,
        f"status: {report.get('status')}",
        f"app: {report.get('appId')}",
        f"scenario: {report.get('scenario')}",
        f"claims: {report.get('claimCounts')}",
    ]
    for claim in report.get("claims") or []:
        lines.append(f"{claim.get('status')} {claim.get('id')} where={claim.get('where')}")
    lines.append(f"proof_boundary: {report.get('proofBoundary')}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=repository_root())
    parser.add_argument("--app", default="calculator")
    parser.add_argument("--scenario", default="mode-switch")
    parser.add_argument("--headed", action="store_true", help="Run Chromium headed.")
    parser.add_argument("--json", action="store_true", help="Emit pure claim-ledger JSON on stdout.")
    args = parser.parse_args(argv)

    report = run_dev_loop(
        repo=args.repo_root,
        app_id=args.app,
        scenario=args.scenario,
        headed=args.headed,
    )
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_render_human(report))
    return int(report["exitCode"])


if __name__ == "__main__":
    raise SystemExit(main())
