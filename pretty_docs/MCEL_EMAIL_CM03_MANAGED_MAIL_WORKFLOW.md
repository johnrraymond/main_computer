# CM03 — My Mail Servers and email address setup

**Status:** CM03 native first cut implemented; live remote acceptance pending.

## 1. Objective and scope

Extend the existing native MCEL Email application with a dedicated **My Mail Servers** workspace. Users must be able to manage infrastructure and provision email addresses on servers they administer, then connect those addresses through the existing email address setup. The ordinary mailbox navigation, message list, reader, compose surface, toolbar and theme must remain intact. This is an additional navigation destination, not a replacement for the main mail workspace.

Use the existing SLH/SEH configuration and deployment workflow as the implementation precedent, including its ability to register a new Coolify target. Keep the Email implementation independent. Do not refactor SLH or SEH or create a shared cross-application deployment engine in CM03. Reconsider consolidation only after both implementations are working.

## 2. Permanent native navigation

Add a navigation item labeled **My Mail Servers**. It is available whether or not any mail accounts are connected, and whether or not any managed servers have been deployed. Existing account and folder navigation is unchanged.

The My Mail Servers work area presents the installation's registered managed mail servers, a meaningful empty state when none exist, and an **Add Mail Server** action. A selected server is the scope for inspecting configuration, deployment status, diagnostics and hosted mailboxes. A server record is independent of an enrolled email account. A server may contain multiple mailboxes; enrolling an account does not create another server.

The Add Mail Server flow permits selecting an existing registered Coolify controller or adding a new target, following the SEH configuration precedent: controller name, HTTP/HTTPS URL, API token, explicit registration, and selection. Registration alone does not deploy anything, move another deployment, or enroll a mailbox. Discover placement through the established controller inventory rather than requiring users to type infrastructure UUIDs. Display deployment progress and results from the existing harness. Do not hardcode the list of controller names or infer mailbox ownership from a controller's network label.

## 3. Entry from email address setup

The existing Connect page in email address setup includes a **My Mail Servers** button. It navigates to the same permanent workspace used by direct navigation, not to another implementation, wizard or modal.

Preserve the originating setup state and requested email address. The workspace uses that context to identify an applicable managed server, if there is an unambiguous verified match. If more than one server is applicable, let the user choose. An unavailable inventory is unknown, not proof that the mailbox or server is absent.

When entered from email address setup, show **Return to email address setup**. The return action restores the originating setup and carries forward the selected server, selected or newly provisioned mailbox, and verified connection information. It remains possible to return without performing a mutation; incomplete setup must remain incomplete rather than being reported as successful. When My Mail Servers is entered directly through ordinary navigation, do not show a return-to-setup action.

## 4. Address resolution and provisioning

| Observed condition | Required workflow |
| --- | --- |
| External server not under the user's verified administrative authority | Existing external-account Connect flow using mailbox credentials. |
| Applicable managed server, requested mailbox exists | Select the existing mailbox and connect using its existing credential, or explicitly authorize administrative password replacement when needed. |
| Applicable managed server, requested mailbox is verified absent | Offer to create that exact mailbox on the existing server from My Mail Servers. Prefill the requested address. |
| No applicable managed server | Offer Add Mail Server; deployment is a separate explicitly authorized operation. |
| Ownership, server match or mailbox inventory is uncertain | Present an unresolved state and allow discovery or explicit selection. Never infer absence or provision blindly. |

For the missing-mailbox case, the user must not need to deploy another server or manually reenter the address. After mailbox creation, verify the identity and authentication readiness, associate it with the original setup context, and enable return to the existing Connect page with the available connection details. Account enrollment is completed there; mailbox provisioning alone does not establish a connected Gofer account. An address created from direct My Mail Servers navigation remains an independently managed mailbox until enrolled.

Example: the user enters `person@example.com`. They administer a server serving `example.com`, but the mailbox is absent. The user follows My Mail Servers from Connect, selects the matching server, authorizes creation of `person@example.com`, and returns to the same email address setup to complete enrollment. No additional mail server is necessary.

```mermaid
flowchart TD
    A[Email address setup: Connect] --> B[My Mail Servers]
    B --> C{Applicable managed server?}
    C -->|Yes| D[Select server]
    C -->|No| E[Add Mail Server]
    E --> F[Select or register Coolify controller]
    F --> G[Authorize deployment and verify readiness]
    G --> D
    D --> H{Requested mailbox exists?}
    H -->|Yes| I[Select mailbox]
    H -->|Verified absent| J[Authorize mailbox creation]
    J --> K[Verify mailbox readiness]
    K --> I
    I --> L[Return to email address setup]
    L --> M[Complete account connection]
    N[Permanent Email navigation] --> B
```

The diagram depicts the successful managed path. Direct navigation need not initiate or return to account setup. Unknown inventory, authorization refusal, failed provisioning and cancellation retain their actual state.

## 5. Authority and lifecycle boundaries

Keep three independent authorities: registered Coolify infrastructure authority, deployment-specific mailbox administrative authority, and individual mailbox authentication. Navigation state, matching domains, and mere visibility of an address do not confer administrative rights.

Use the existing protected backend credential and enrollment mechanisms. Carry references or an opaque protected enrollment context across navigation, not plaintext API tokens or generated mailbox passwords in URLs, browser storage, diagnostics or reports. The UI calls authenticated native Email operations; the harness remains the deployment and verification authority. Do not invent a second browser-side deployment engine.

Deployment, mailbox creation, password replacement, administrative withdrawal and undeployment require deliberate authorized actions with exact target identity. Password replacement must not be presented as retrieval of an existing password. CM05A has established scoped in-place replacement of an enrolled mailbox's Gofer credential; CM05B uses its coordinated transaction instead of the legacy reset. Do not silently invalidate an existing account. Uncertain operations are reconciled before retrying. Ordinary SMTP/IMAP operation must remain independent of the continued availability of mailbox administrative authority.

## 6. Implementation and acceptance baseline

- CM01E: live Coolify discovery and exact placement on `coolify-b`; no deployment authority claimed from that campaign.
- CM02A: live disposable remote Docker Mailserver deployment and SMTP/IMAP roundtrips for implicit TLS and STARTTLS, followed by Coolify resource absence.
- CM02B: live remote mailbox discovery, creation, administrative password reset, old-credential rejection, preservation of mail and unrelated identities, mailbox-admin token withdrawal and continued authenticated mail operation. Report `b5bb4ddda45e7df93fba22fd`.
- RFC12: local folder/flag campaign live PASS; existing RFC functional witnesses are the baseline for later native remote acceptance.

These earlier harness results do not establish that the native UI uses CM02B end to end, or that public MX delivery, production DNS/certificates, independent Docker cleanup, or Coolify credential withdrawal are certified. The disposable fixture TLS configuration and high ports are not production defaults. The visual twiddle was subsequently approved and implemented as the native first cut described in section 8.

## 7. CM03 acceptance criteria

| ID | Required observation |
| --- | --- |
| CM03-NAV-01 | My Mail Servers is reachable from permanent Email navigation with zero or multiple enrolled accounts; ordinary mail navigation and layout remain intact. |
| CM03-NAV-02 | Direct entry lists managed servers or an honest empty/unavailable state, permits adding a server, and has no Return to email address setup action. |
| CM03-INF-01 | The user can select a registered Coolify controller or register a new target following the SEH configuration pattern; registration does not deploy anything. |
| CM03-SETUP-01 | The Connect page opens the same My Mail Servers workspace and preserves the original requested address and setup state. |
| CM03-SETUP-02 | The requested address is matched to an applicable verified managed server when unambiguous; ambiguous or unavailable inventories do not trigger automatic mutations. |
| CM03-BOX-01 | A verified existing mailbox is selectable without redeploying its server. |
| CM03-BOX-02 | A verified missing mailbox on an owned server can be created with its requested address prefilled, explicit authorization and verified readiness. |
| CM03-RETURN-01 | Return to email address setup restores the originating context and selected/provisioned mailbox; no retyping of information already securely available. |
| CM03-RETURN-02 | Returning without completing provisioning does not fabricate success, lose the entered address or enroll an account. |
| CM03-BOUNDARY-01 | Provisioning a server, provisioning a mailbox and enrolling a Gofer account remain separately observable operations. Existing external account setup still works. |
| CM03-BOUNDARY-02 | No exposed administrative secrets, duplicate deployment engine, automatic uncertain mutation retry, or modifications to SLH/SEH. |

Native live remote acceptance follows in CM04, including independent verification of mailbox creation, enrollment and subsequent mail operation. The approved first-cut layout is implemented as described in section 8; live certification remains outstanding.


## 8. Native first-cut implementation

The approved workspace is projected by `mcel_apps/email/application.js` and hosted by `mcel_email_application.py`, using the authenticated Email port and `mcel-email-managed-servers.js`. The ordinary semantic mailbox, reader and compose surfaces remain intact. The Connect shortcut returns to the same form, preserving nonsecret fields. Native form passwords are intentionally cleared on navigation; a generated mailbox credential is retained in the protected journal and never projected into the browser. An independently known existing password may need to be entered again at Connect. Server provisioning, mailbox provisioning and account enrollment are distinct requests.

`mcel_email_managed_servers.py` uses CM02's protected journal and placement/lifecycle functions; the verified Mother registry registration primitive is reused without editing SLH or SEH. Registration is distinct from deployment. A new registered HTTP origin requires explicit acceptance of cleartext management transport. Deployment, recovery, mailbox mutations and removal use journaled background operations, with exact target confirmation where applicable. A managed deployment uses standard SMTP/IMAP ports (25, 465, 587, 993) and administration HTTPS port 19443. The CM02B administrator is extended from fixture-only identities to the single managed domain, with bootstrap identity reserved and no host shell or Docker socket. Domain ownership, DNS, host certificate, ports and firewall must be provisioned/confirmed by the operator; no automatic DNS/ACME provisioning is claimed. Public MX delivery and certificate renewal are not certified. Legacy RFC registry records are displayed separately and require migration before management; disposable CM02 journals are excluded. The native operation receipts expose state/checks, not credentials. The legacy CM03 password reset of already enrolled identities remains refused; CM05A supplies a separate coordinated replacement operation. Destructive server removal is refused while a hosted Gofer account is connected.

The local browser tests exercise native navigation, server/controller configuration, provisioning-to-return, and separate enrollment against simulated authenticated API responses. Backend tests exercise journal/authority boundaries and actual account-file mutation. CM04 remains the live remote browser/gateway acceptance gate; do not equate simulated UI results with remote deployment certification.

## 9. CM04A scope clarification

Ordinary user password change/reset is closed as an Email application requirement: it belongs to the mail service/provider. Retain the administrative reset operation and the guard against resetting an already enrolled mailbox. In-place connection credential replacement is a distinct client capability implemented by CM05A/CM05B, not a provider password recovery interface. The separate user-facing mail-service password portal is deferred. The feature-completeness ledger and complete native acceptance contract in `pretty_docs/MCEL_EMAIL_CM04_FUNCTIONAL_ACCEPTANCE.md` govern CM04, including fixture TLS and real remote owner/ordinary-user witnesses. CM04B-R adds an explicit disposable test TLS mode to Add Mail Server: unique logical `.test` domain, registered local controller IPv4, CM02B high ports, and no public MX/port 25. Persistent server configuration retains its existing operator-provided DNS and certificate prerequisites. The acceptance harness temporarily installs the constrained CA in Gofer with explicit restart authorization, removes local fixture accounts and trust, and retains the current remote fixture for inspection. The next authorized campaign removes only verified prior fixtures on the selected controller/network using CM02’s journaled undeploy and absence checks.
