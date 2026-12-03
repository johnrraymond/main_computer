# Secure Local Hub — canonical MCEL administration

`mcel_apps/slh/application.js` is the executable semantic source; `main_computer/mcel_slh_application.py` compiles and hosts the P3 workspace. The same application serves This Computer, Network SLH and Remote SEH. Opening the application is observation-only; consequential operations require an explicit operator action and the appropriate target and backend authorization. Local identity selection is not administrator authorization. A remote connection must not confer local authority. Software Authenticator disclosure is identity-scoped. Deployment, enrollment, identity lifecycle and service controls remain bounded by the existing service ports and backend. An empty unverified Worker display is not evidence of zero Workers. The source-only host-bound package has no scaffold contract or runtime dependencies. Retired scaffold files and the superseded network application are pending guarded physical removal. No live acceptance is inferred from enrollment or isolated tests.

Operator and backend references: `pretty_docs/secure-local-hub-administrator-manual.md` and `pretty_docs/slh-backend-current-capabilities.md`.

```mcel-app
id: slh
title: Secure Local Hub
status: implemented
current_runtime_status: structural-only
target_runtime_status: scope-limited-semantic-runtime
dominant_object: Target-scoped organization identities and SLH/SEH lifecycle
primary_user_goal: Inspect and administer explicitly selected local or remote services using authorized identities.
current_sources:
  - mcel_apps/slh/application.js
  - main_computer/mcel_slh_application.py
verification: Isolated composition and authority tests; live operational acceptance separate.
```

```mcel-use-case
id: slh.use-case.manage-target
app: slh
status: implemented
type: administration
primary_object: Selected administration target
user_goal: Inspect local, network SLH or remote SEH and invoke authorized lifecycle and identity operations.
acceptance: One compiled semantic application; distinct target context and no implicit service startup.
```

```mcel-region
id: slh.region.generated
app: slh
status: implemented
region: Generated workspace
role: generated-application-surface
responsibility: Compose identity selection, target controls, identity administration, SEH lifecycle and evidence without authored HTML layout.
```

```mcel-requirement
id: slh.requirement.nonfiction
app: slh
status: implemented
type: safety
aspect: observation
object: Worker inventory
requirement: Never fabricate Workers or infer an empty fleet from an inaccessible authenticated inventory.
acceptance: Unauthenticated inventory is AUTH_REQUIRED or NOT_OBSERVED with unobserved counts.
```

```mcel-requirement
id: slh.requirement.target-authority
app: slh
status: implemented
type: safety
aspect: authorization
object: Administration target and identity
requirement: Keep local, network and remote SEH authority separate; explicit identity selection is not authentication.
acceptance: Read and consequential capabilities remain distinct; mismatched targets are refused by the existing adapter and services.
```

```mcel-intent
id: slh.intent.observe
app: slh
status: implemented
intent: Refresh identity and lifecycle observations
risk: read-only
requires: Existing observation boundary; unavailable is a valid result.
produces: Typed source-attributed observation.
```

```mcel-intent
id: slh.intent.administer
app: slh
status: implemented
intent: Explicit identity, organization and SEH administration
risk: security-sensitive
requires: Explicit operator action, correct target and backend authority for the operation.
produces: Bounded operation result or explicit refusal.
```

```mcel-acceptance
id: slh.acceptance.canonical-operations
app: slh
status: specified
requires:
  - Valid P3 semantic composition without authored HTML or layout
  - Canonical route and three target contexts with one semantic application identity
  - Distinct observation and consequential capability declarations
  - Unobserved inventory is not a verified empty fleet
  - Target-scoped identity and lifecycle controls with no implicit administrative authority
  - Isolated regression proof distinct from live service acceptance
```

```mcel-finding
id: slh.finding.live-acceptance
app: slh
status: open
aspect: evidence
severity: info
problem: Source enrollment and isolated acceptance do not prove current live service behavior.
desired_behavior: Admit live operational evidence separately; retain structural-only package certification until the applicable gate passes.
```
