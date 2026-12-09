# RFC01 — managed conventional mail lifecycle, first implementation

## Apply and run

Extract the patch at repository root, keeping GCRC01/GCRC02/GOFER03 applied. Restart Main Computer with its normal authenticated HTTPS gateway to load the new email route and native DSL. No Gofer image rebuild or system-clock change is part of this patch.

Start with the local campaign, from the repository root in the existing venv:

```powershell
python -m tools.mcel_email_rfc_functional --suite docker --authorize-disposable-writes --authorize-gofer-restart --timeout 300
```

It uses the installed Gofer and a disposable Docker Mailserver stack, two enrolled addresses (SMTP implicit TLS and STARTTLS respectively) and a third control identity. The test temporarily adds a constrained test CA to the existing Gofer container's CA store; the fixture joins Gofer’s existing built-in bridge and uses its verified private IPv4 endpoint. Gofer is never attached to a disposable fixture network. Gofer restart authorization is mandatory for CA activation/removal. The campaign does not deliberately restart the Main Computer CLI by default. To explicitly test CLI persistence, add both `--test-cli-restart-persistence` and `--authorize-cli-restart`; to explicitly test Gofer restart persistence, add `--test-gofer-restart-persistence`. These checks remain `NOT_REQUESTED` when omitted. Docker fixture setup and cleanup still restart Gofer to activate and remove the run-owned test CA; bounded forwarding recovery may also restart Gofer. No Windows trust store modifications. Docker Compose, its image pull, and the installed production gateway/browser harness must be functional. No other Gofer instance is created. A rootless/non-writable container or unsupported CA store will block the campaign.

After local success use `--suite coolify` instead, with the same flags. This requires a dedicated test host with unused mail ports, matching public DNS and a valid host certificate under `/etc/letsencrypt`, and a Coolify API token with service deployment, deletion, read and terminal capabilities. The API terminal feature must be supported and enabled at the instance and team levels. It is version-dependent; unsupported or unverifiable responses block rather than pretending that deployment implies mailbox administrative authority. Do not use an existing production mail host for destructive acceptance. The token is entered via getpass, never in the command line.

For `--suite yahoo`, use two dedicated unconnected Yahoo test mailboxes and application passwords. No infrastructure operations are attempted. No Atomic-to-RFC cross-provider delivery is attempted in any mode.

An isolated live-update browser failure (including a failure after submission acknowledgement) remains a failed stage, but the campaign continues to the independent attachment and folder/flag checks. The send is never replayed. If a send was attempted, the harness observes local delivery where possible and independently inspects the exact recipient message through IMAP BODY.PEEK before cleanup. Receiver readiness, submission, focus, and projection are separately reported. The report contains sanitized failure categories and read-only UI evidence; it does not refresh or reselect the open mailbox. Unexpected non-browser errors and exact-message integrity violations remain fail-fast.

Reports: `runtime/reports/mcel_email_rfc_functional/<run-id>/report.json`. Read the coverage limits: PASS means the implemented stages passed, not blanket provider certification. The existing Gofer core helper's forward lane is a new A-to-B send, not a native forward-existing-message test.

## Recovery and cleanup

The private journal records baseline account inventory, reserved mailbox identities, resource labels and exact remote UUIDs before writes, without recording mailbox passwords or API tokens. Cleanup runs on success, test failure and ordinary interruption. Hard termination cannot execute finally; rerun with the original run ID:

```powershell
python -m tools.mcel_email_rfc_functional --cleanup RUN_ID --authorize-disposable-writes --authorize-gofer-restart
```

Coolify and Yahoo recovery reprompt for credentials. An uncertain create, unavailable service, missing UIDPLUS, ambiguous binding or failed deletion is an incomplete cleanup, not a PASS. Yahoo cleanup verifies exact fixture subject, envelope and body before UID STORE / UID EXPUNGE; no global expunge. Local Docker cleanup is limited to the unique Compose project and its labeled resources. Remote deletion requires the exact run marker, UUID and description, and disables global Docker cleanup. DNS and external certificate files are not created or modified by the harness. No unrelated password is ever reset by acceptance. No preexisting Gofer account is removed. Private journals remain as recovery/audit records.

## Native app

Add Account > managed setup exposes Coolify authority verification, deploy, list managed servers, discover hosted identities, connect initial mailbox, create mailbox, reset an externally created mailbox and connect it, resume an incomplete enrollment, and withdraw/restore the stored authority. A reset requires exact address confirmation. The API accepts only a registered managed server and predefined mailbox operations, not arbitrary shell. An enrolled mailbox reset is deliberately refused until Gofer in-place credential replacement is certified. The generated mailbox password is independent of the server key. The server key and pending enrollment credential are stored in the existing installation-private ACL-protected state directory. No plaintext generated mailbox password is sent to the Coolify terminal; password hashes remain sensitive configuration material. Existing provider setup is unchanged.

The frontend is a native Add Account workspace rather than a separate modal. Deployment is a two-step workflow (deploy, connect initial mailbox after readiness). Server UUID/project/environment fields are manual in this first version. Remote admin is implemented through a version-dependent Coolify terminal API and a fixed Docker Mailserver file provisioner. The current registry supports servers deployed by this installation, not arbitrary third-party server adoption. The Coolify harness shares the production provisioning/admin code but does not yet drive every management form through the browser. Native conventional account enrollment and mail operations are driven through the browser. The harness verifies administrative reset of a disposable previously unconnected identity, old/new SMTP and IMAP auth, preserved preexisting message, and unaffected control mailbox. It does not yet exercise in-place replacement of enrolled credentials, live authority withdrawal, explicit Gofer invalid-certificate rejection, deliberate outage/retry recovery, all persistence variants, or native forward-existing-message. The harness does not claim those as certified.

The remote Compose is a minimal conventional mail-service baseline, not a hardened public deployment certification. The domain operator must arrange DNS/MX, PTR, port 25, SPF, DKIM, DMARC, certificate provisioning/renewal, abuse controls, backups and production hardening. The fixture's default antispam/antivirus settings are deliberately minimal. Deployment cannot assume public Internet delivery just because the container starts.


### RFC11 — Folder-only certification and independent witnesses

After core delivery, live-update and attachment acceptance have passed, use
`--only-folders` with the existing Docker suite and authorization flags to
provision fresh disposable identities and exercise read/unread, inbox/spam,
trash, restore and permanent deletion without repeating those certified suites.
The report explicitly limits its scope to folders and flags. Deliberate restart
persistence testing is not available in this mode. Fixture setup and cleanup
may still restart Gofer for temporary certificate trust.

Each folder mutation has separate submission, autonomous browser projection,
local membership and independent provider checks. Browser projection must match
a complete scoped backend response and a completed autonomous refresh, not a
cleared list. An unfiltered response is acceptable only if it represents the
complete folder and excludes the exact fixture. No manual refresh, navigation
or sync is used to establish this witness. A failed UI check remains failed.
Subsequent mutations require successful local and remote membership checks; no
uncertain mutation is repeated. Final deletion and sender-copy preservation
are verified separately. The campaign remains INCOMPLETE if any check fails.


### RFC12 — network lifecycle isolation

The Docker fixture uses the existing built-in bridge, not a network attached to Gofer by acceptance. The harness verifies the installed Gofer identity and bridge, the run-owned fixture container and its private IPv4 address. The temporary CA is constrained to the exact fixture IP, original test hostname and loopback. The disposable server is restarted once to load the new certificate; any endpoint change blocks the run. Loopback published ports remain the independent host witness. Private-target exceptions are narrowly scoped to that IP and the three protocol ports and revoked before the fixture is destroyed. No global network change is made. If enrollment removal, exception revocation, CA removal or legacy network detachment fails, preserve resources and the journal for cleanup retry. No compose down may invalidate a live Gofer dependency.

Folder source and deletion checks identify the exact fixture; unrelated cached messages matching the same campaign tag are allowed. Uncached candidates cannot prove absence. Verify remote membership and local membership before the autonomous browser witness; the browser's visibility and projection requirements remain mandatory. One identity-checked recovery is permitted for a read transport error, never replaying a mutation.
