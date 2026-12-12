# Main Computer: Atomic Mail -> native Gofer JMAP

The MCEL application reads Gofer's persistent store after the verified cutover.
Atomic is a native Gofer JMAP account, not a second foreground retrieval lane.
The custom image adds rotating Atomic agent authentication to Gofer's existing
JMAP client and includes the pinned Atomic CLI solely to renew expired sessions.
The existing Gofer database/volume remains authoritative. No mail database or
persistent copy of messages is created by Main Computer.

## Operator procedure (Windows, from repository root)

1. `python -m tools.mcel_email_gofer_migrate build`
   Builds the same source revision identified in the current pinned image's
   OCI label; refuses to guess a version. Resolves and pins the SDK package
   version (or use `--sdk-version X.Y.Z`). Requires Docker, git, Node/npm and
   network access. Build logs are under runtime/reports/mcel_email_gofer_migrate.
   This stage does not replace a running service.
2. Stop the MC CLI/viewport and close Email browser tabs. Leave Docker running.
3. `python -m tools.mcel_email_gofer_migrate install --authorize-gofer-replacement`
   Stops Gofer, creates a stopped-container backup and an independent snapshot
   of its existing volume, and runs the new immutable image on the original
   volume. Existing credentials and ports are retained. No volume is removed.
4. `python -m tools.mcel_email_gofer_migrate migrate --authorize-enrollment`
   Imports only credentials of known owned Atomic accounts, tests the native
   connection, enrolls and verifies local RFC822 originals against up to 20
   remote message IDs per all-mail/inbox sample. The verification repeats after
   Gofer restart, with new Atomic bearer issuance temporarily denied. On
   successful proof, it writes the installation-private cutover gate.
   A genuinely empty existing Atomic account cannot establish a populated
   persistence proof: it blocks migration until a message is available. A
   newly registered empty account follows the native enrollment path.
5. Only after `MC_GOFER_ATOMIC CUTOVER PASS`, restart MC CLI and refresh Email.
   Run `python -m tools.mcel_email_profile --folders inbox` to measure the
   local-store path across configured accounts. Run live acceptance as well.

`python -m tools.mcel_email_gofer_migrate status` reports migration phases.
If a step says BLOCKED, do not delete containers, volumes, journals or manually
create the cutover marker. Supply the output; a failed pre-write connection test
is retryable but an ambiguous account creation is not. If a migration is in
progress, Email is held unavailable until certification, preventing duplicate
legacy and native accounts. The backup remains available for deliberate recovery.
If the process is killed during the offline proof, the proof marker may remain;
status and logs should be inspected before clearing it. The backup is a snapshot
at replacement time, not a second running cache or a continuously synced backup.

Existing Gofer accounts are not re-enrolled or modified. Local-only hydration
may report unavailable originals for messages not yet fully stored. The native
Gofer sync and any delivery/flag operations remain subject to provider support.
The migration proof is bounded; it is not a full historical inventory, outgoing
mail, or provider feature certification. No test mail is sent by the tool.
