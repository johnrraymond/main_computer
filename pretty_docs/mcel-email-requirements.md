# Email — canonical MCEL application authority

The executable semantic source is `mcel_apps/email/application.js`, hosted by `main_computer/mcel_email_application.py`. Gofer owns credentials, message persistence and synchronization. The native mail ports, managed server host subprogram, credential modal and Email geometry remain active. The desktop launches the canonical route; the old desktop mount and inactive package descriptors are retired. CM04–CM06 scoped live results are tracked independently of structural enrollment; public managed-server deployment is deferred.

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
user_goal: Connect, navigate, read, search, compose and administer mail without changing account identity.
acceptance: Account and folder targeting remains exact; My Mail Servers is independently available.
```

```mcel-region
id: email.region.generated
app: email
status: implemented
region: Generated workspace
role: generated-application-surface
responsibility: Compose mailbox navigation, messages, reader, enrollment, credential controls and managed server workspace through the canonical host.
```

```mcel-requirement
id: email.requirement.secure-boundary
app: email
status: implemented
type: safety
aspect: authorization
object: Email account and operation
requirement: Authenticate mail operations through Main Computer; preserve Gofer ownership of credentials and mail state; bind writes to explicit targets.
acceptance: No owner token exposure, credential leakage through semantic receipts or silent retry of uncertain sends.
```

```mcel-requirement
id: email.requirement.managed-mail-authority
app: email
status: implemented
type: safety
aspect: authorization
object: Managed server and mailbox
requirement: Separate infrastructure administration, mailbox administration and mailbox authentication.
acceptance: Navigation does not confer administrative authority; connected mailbox password changes use the coordinated recoverable operation.
```

```mcel-intent
id: email.intent.send
app: email
status: implemented
intent: Submit reviewed message
risk: consequential
requires: Explicit user action and verified sending account.
produces: Submission result distinct from independent delivery evidence.
```

```mcel-acceptance
id: email.acceptance.package
app: email
status: specified
requires:
  - Valid source-only host-bound package and canonical native route
  - Generated navigation and semantic operation declarations
  - Authenticated Gofer boundary and consequential send admission
  - Native browser regression and scoped live evidence kept separate
```

```mcel-finding
id: email.finding.certification
app: email
status: open
aspect: evidence
severity: info
problem: Structural enrollment and scoped RFC fixture tests do not establish universal provider compatibility or public mail operation.
desired_behavior: Preserve separate evidence for live provider behavior, isolation, and remaining operational boundaries.
```
