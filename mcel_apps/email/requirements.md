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
acceptance: Add Account remains the account enrollment destination when the observed account inventory is empty. My Mail Servers remains independently available regardless of account inventory. Connected accounts become primary mailbox navigation. Multiple accounts enable Unified Inbox.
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

## Managed mail server workflow — CM03

The agreed navigation and workflow contract is in `pretty_docs/MCEL_EMAIL_CM03_MANAGED_MAIL_WORKFLOW.md`. It supersedes the placement of managed server administration inside the Add Account forms described in RFC01, without replacing existing external-account enrollment or the ordinary mail workspace. The CM03 native first cut implements this workflow. Live remote deployment through the UI remains subject to CM04 acceptance.

```mcel-use-case
id: email.use-case.managed-mail-servers
app: email
user_goal: View and administer my mail servers, deploy a new server, or provision an address on an existing managed server.
acceptance: My Mail Servers is a permanent native navigation destination. It lists existing managed servers and permits adding a server or registering a Coolify target. From the Connect page, the user can enter this workspace with the requested address and return to the preserved account setup after selecting or provisioning a mailbox. Direct navigation does not expose a return-to-setup action.
```

```mcel-requirement
id: email.requirement.managed-mail-authority
app: email
type: safety
requirement: Keep infrastructure administration, mailbox administration and individual mailbox authentication distinct. Server and mailbox mutations require explicit authorization and exact target identity. Credentials remain in protected backend storage; navigation context is not administrative authority.
acceptance: A managed missing mailbox can be provisioned without creating a new mail server, then connected through the original account setup. No new server or mailbox is created merely by navigating. Administrative authority withdrawal does not disable already enrolled mailbox authentication.
```
