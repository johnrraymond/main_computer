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
