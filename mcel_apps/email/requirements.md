# Email — canonical native MCEL application

The author-owned application source is `application.js`. The canonical host renders semantic composition using the shared MCEL runtime. The Gofer service owns provider credentials, mail storage and synchronization. The package is source-only (host-bound template 0.2.0); inactive contract descriptors and desktop shims are retired. The active native host assets remain required.

```mcel-app
id: email
title: Email
status: implemented
current_runtime_status: structural-only
target_runtime_status: scope-limited-semantic-runtime
dominant_object: Connected accounts and their mailboxes
primary_user_goal: Enroll supported accounts, read and send mail, and administer explicitly selected managed servers.
current_sources:
  - mcel_apps/email/application.js
  - main_computer/mcel_email_application.py
verification: Canonical package and isolated browser checks; scoped live operational evidence separate.
```

```mcel-use-case
id: email.use-case.mailbox
app: email
status: implemented
type: administration
primary_object: Selected account and mailbox
user_goal: Connect, navigate, read, search, compose, reply and administer mail without changing account identity.
acceptance: Account and folder targeting remains exact. Add Account remains the account enrollment destination when the observed account inventory is empty. My Mail Servers remains independently available regardless of account inventory. Connected accounts become primary mailbox navigation. Multiple accounts enable Unified Inbox.
```

```mcel-region
id: email.region.generated
app: email
status: implemented
region: Generated workspace
role: generated-application-surface
responsibility: Compose account and mailbox navigation, messages, reader, enrollment, compose forms, credential controls and managed server workspace through the canonical host from semantic source.
```

```mcel-requirement
id: email.requirement.secure-boundary
app: email
status: implemented
type: safety
aspect: authorization
object: Email account and operation
requirement: Authenticate all mail operations through the Main Computer backend; preserve Gofer ownership of provider authentication, credentials, persistence and mail state; keep internal Gofer owner credentials and session tokens server-side; bind writes to explicit targets.
acceptance: No direct browser access to the native Gofer owner session, owner token exposure, plaintext mail transport enrollment, credential leakage through semantic receipts or silent retry of uncertain sends.
```

```mcel-intent
id: email.intent.send
app: email
status: implemented
intent: Submit reviewed message
risk: remote-mutation
requires: Explicit user action and review, verified sending account, recipient, subject and message body.
produces: Submission result distinct from independent delivery evidence.
```

```mcel-acceptance
id: email.acceptance.package
app: email
status: specified
requires:
  - Complete valid source-only host-bound package, virtual browser projection and canonical native route
  - Native semantic source compilation, generated navigation and semantic operation declarations
  - Authenticated Main Computer backend and Gofer boundary with consequential send admission
  - Native browser regression and live provider acceptance reported separately from structural acceptance
```

```mcel-finding
id: email.finding.certification
app: email
status: open
aspect: evidence
severity: info
problem: Structural enrollment and scoped CM04–CM06 live campaigns do not establish universal provider compatibility or public mail operation. Google and Microsoft OAuth integration, per-local-user mailbox isolation, full supervised backend restart and live UI interruption recovery are not certified by those campaigns.
desired_behavior: Preserve separate evidence for structural and native browser acceptance, scoped integrated gateway and provider behavior, isolation, and remaining operational boundaries. Do not infer broader certification from the scoped live receipts.
```

## Managed mail server workflow — CM03

The agreed navigation and workflow contract is in `pretty_docs/MCEL_EMAIL_CM03_MANAGED_MAIL_WORKFLOW.md`. It supersedes the placement of managed server administration inside the Add Account forms described in RFC01, without replacing existing external-account enrollment or the ordinary mail workspace. The CM03 native first cut implements this workflow. Live remote deployment through the UI remains subject to CM04 acceptance.

```mcel-use-case
id: email.use-case.managed-mail-servers
app: email
status: implemented
type: administration
primary_object: Managed server and mailbox
user_goal: View and administer my mail servers, deploy a new server, or provision an address on an existing managed server.
acceptance: My Mail Servers is a permanent native navigation destination. It lists existing managed servers and permits adding a server or registering a Coolify target. From the Connect page, the user can enter this workspace with the requested address and return to the preserved account setup after selecting or provisioning a mailbox. Direct navigation does not expose a return-to-setup action.
```

```mcel-requirement
id: email.requirement.managed-mail-authority
app: email
status: implemented
type: safety
aspect: authorization
object: Managed server and mailbox
requirement: Separate infrastructure administration, mailbox administration and individual mailbox authentication. Server and mailbox mutations require explicit authorization and exact target identity. Credentials remain in protected backend storage; navigation context is not administrative authority.
acceptance: A managed missing mailbox can be provisioned without creating a new mail server, then connected through the original account setup. No new server or mailbox is created merely by navigating. Administrative authority withdrawal does not disable already enrolled mailbox authentication. Connected mailbox password changes use the coordinated recoverable operation.
```

## Feature completeness and live remote acceptance — CM04

The authoritative feature-completeness ledger, DNS/TLS audit, and native remote acceptance contract are in `pretty_docs/MCEL_EMAIL_CM04_FUNCTIONAL_ACCEPTANCE.md`. Preserve the distinction between source implementation, simulated browser evidence, and scoped live provider evidence. CM03 native implementation is not yet live-certified. CM04 exercises an automatically allocated, run-owned test mail domain through the actual native My Mail Servers and Connect workflows with independent protocol and cleanup witnesses.

Password management scope: My Mail Servers retains owner-authorized mailbox creation and administrative reset. Ordinary-user password change and recovery belong to the provider or remote mail service, not this application; no user-reset control is required in Email. CM05A verifies scoped backend in-place connection credential replacement and managed coordinated reset/recovery. CM05B exposes those operations through native credential modals. The old administrative reset remains refused for connected accounts; use the coordinated CM05A operation instead. The remote user password-management portal is a separate future server feature.

Live acceptance must distinguish managed-server administration, ordinary mailbox authentication, and infrastructure authority. CM04 uses CM02B’s unique logical `.test` domain, registered controller IP, dedicated high ports and constrained fixture TLS, without public DNS changes, public certificate issuance or remote shell access. Retain the current remote service for operator inspection; at the start of the next authorized run, automatically undeploy verified prior CM04 fixtures on the selected controller/network using CM02, with confirmed local cleanup and no connected hosted accounts. Verify absence before deploying again; never remove unrelated resources or replay uncertain deletes. At the end of each run clean up disposable local Gofer enrollments, test sessions and fixture trust. Verify exact resource identity, independent message delivery and preservation of incumbent Gofer storage/networking. Public MX delivery, production DNS/TLS, renewal, legacy migration, provider credential replacement and separate local-principal isolation are not certified by a managed fixture transport PASS. Only explicitly authorized Gofer restarts for temporary fixture trust installation/removal are permitted; no CLI restart or Gofer network changes.

CM04 live run `55010953cbe6502335394798` verified the native managed deployment, mailbox administration, account connection, core mail, attachments, folder/flag operations, authority withdrawal and cleanup within the disposable fixture scope. The sole failed functional checkpoint was autonomous open-inbox arrival; independent provider delivery and local Gofer hydration passed. The local workspace choice must remain valid beyond the external observation freshness horizon and must not require manual refresh/navigation. CM04B-R6 provides `--only-live-update` with a 61-second open-inbox dwell and unchanged exact visible-row and independent protocol witnesses. Full workflow certification remains incomplete pending that focused live evidence; previously untested coverage limits remain unchanged.

## Credential replacement — CM05B

The normative integration and acceptance contract is `pretty_docs/MCEL_EMAIL_CM05B_CREDENTIAL_UI.md`. This is an existing-account mutation, not enrollment, provider password recovery, or another credential store. Native modal and semantic capability admission are required. Live UI verification remains separate from the CM05A backend proof.

## MCA15 — canonical retirement

The CM04–CM06 scoped live campaigns passed (CM04 `428ac6f21ab64a949e1768b1`, CM05 `50ca631903cbcdd714449b1d`, CM05A `647ee92f25db86274e1082f0`, CM05B `2fef4d041688099a62d54cb8`, CM06 `52f8829fd70c15f125fcbc63`). These reports are separate from structural package certification. Provider-specific authentication, full local-principal isolation, full supervised backend restart, live UI interruption recovery and public production mail remain outside the certified scope. MCA15 changes no mail operation or storage authority. See `pretty_docs/mcel-email-requirements.md` for registry enrollment.
