# Email — canonical native MCEL application

The author-owned application source is `application.js`. The canonical host renders semantic composition using the shared MCEL runtime. The Gofer service owns provider credentials, mail storage and synchronization. These package contracts are inactive compatibility descriptors; they are not a second UI or a second mail adapter.

```mcel-app
id: email
title: Email
status: canonical-cutover
current_runtime_status: structural-only
primary_user_goal: Manage connected mail accounts through Main Computer.
```

```mcel-use-case
id: email.use-case.mailbox
app: email
user_goal: Connect an account and navigate its folders, search and read mail, and compose or reply.
acceptance: Add Account is the only destination when the observed account inventory is empty. Connected accounts become primary navigation. Multiple accounts enable Unified Inbox.
```

```mcel-region
id: email.region.generated
app: email
role: generated-application-surface
responsibility: Generate account navigation, mailbox, reader, enrollment and compose forms from semantic source.
```

```mcel-requirement
id: email.requirement.secure-boundary
app: email
type: safety
requirement: All mail operations use the authenticated Main Computer backend. Internal Gofer owner credentials and session tokens remain server-side. Provider authentication and persistence remain engine-owned.
acceptance: No direct browser access to the native Gofer owner session; no plaintext mail transport enrollment; no silent retry of uncertain sends.
```

```mcel-intent
id: email.intent.send
app: email
risk: consequential
requires: Explicit user review, verified sending account, recipient, subject and message body.
produces: Submission result, not independent proof of delivery.
```

```mcel-acceptance
id: email.acceptance.package
app: email
requires:
  - Complete valid repository package and host-bound virtual browser projection
  - Native semantic source compiles with generated navigation
  - Authenticated backend capability boundary and consequential send operation
  - Live provider acceptance reported separately from structural acceptance
```

```mcel-finding
id: email.finding.certification
app: email
status: structural-only
finding: Core Gofer laboratory mail functionality is established separately. The native Email package still requires live integrated gateway, provider and browser acceptance. Google and Microsoft OAuth integration is not certified.
```
