# GLR07F — Open Shelf reference website

Open Shelf is an ordinary authored Web Studio project, not a Great Library-specific application, new runtime registry or replacement for the historical React websites. The three reference source files are in `tools/fixtures/glr07f/`. The project selects the existing `great-library` packaged runtime and uses only same-origin `/api/v1` routes from the existing runtime inspector's OpenAPI contract.

## Create and publish

From the Main Computer checkout inside MCGLUnified:

```powershell
python -m tools.great_library_reference_site --site open-shelf --write
```

The command creates a new saved website through the ordinary project and runtime authorities, sets the Great Library selection, and saves HTML/CSS/JS using revision checks. It refuses existing or archived IDs; use another fresh `open-shelf-*` ID if necessary. It does not deploy, start containers or contact Coolify. If creation fails midway, inspect the saved project rather than overwriting it.

Open Web Studio, select Open Shelf, inspect Backend and content runtime (including the existing full OpenAPI JSON), then use Deployment and publishing to plan and publish in the local lane. For remote publication, use the existing registered Coolify placement and a distinct HTTPS domain. No additional credentials, database setup, legacy React site, or Node build is necessary. Local and remote lanes provision independent backends; content is not synchronized between them.

Alternatively create an ordinary new website manually, select Great Library alone, and save the three reference source files in the respective HTML, CSS and JS source editors. Do not overwrite the adopted Great Library website.

## Use the reference site

The catalogue and reader require no wallet. Search published titles, select a free text edition, and read its UTF-8 bytes. The reader checks the content digest and renders only text; it will not execute uploaded HTML. This example limits author text to 1 MiB, although the runtime contract admits larger assets. Restricted and other media editions are not supported by this example.

For publishing a free book, use a compatible injected EIP-1193 wallet (`eth_requestAccounts`, `eth_accounts`, `personal_sign`). Verify the website origin independently and enter the expected deployment ID and network scope from its **latest finished verified publishing receipt**, not from an arbitrary signature prompt. Local loopback or HTTPS is required. The scope is available under `packaged_runtime_verify` in the receipt at `runtime/reports/web-studio/publishing/<receipt_id>.json`. For example (replace the receipt ID):

```powershell
$r = Get-Content "runtime/reports/web-studio/publishing/<receipt_id>.json" -Raw | ConvertFrom-Json
if ($r.site_id -eq 'open-shelf' -and $r.state -eq 'finished' -and $r.verified -and $r.packaged_runtime_verify.verified) {
    $r.packaged_runtime_verify | Select-Object deployment_id,network_scope
}
```

Fill in the author name, title, description, collection and book text. The page validates the runtime scope and authentication challenge, signs the original message, obtains a bearer session, sends the text asset and digest, validates the immutable edition manifest, then signs it to publish. The signed expiration must be a positive safe integer and match the challenge envelope. Its temporal validity and one-time use are enforced by the backend database, not by an unsynchronized browser wall clock. A server rejection ends the attempt before author or publication mutations. The wallet never supplies a private key to the site. Tokens are held only for the operation and logout is attempted afterward; if revocation is not confirmed the page reports it. The reference does not implement persistent draft recovery, so do not repeatedly retry an uncertain publication blindly. It does not request payments or expose the operator/settlement APIs. Real wallet-extension interoperability is not certified by these tests.

## Acceptance

```powershell
python -m pytest -q --confcutdir=tests tests/test_great_library_reference_site.py
```

Isolated tests: create and inspect, local plan and remote artifact capture, actual Chromium DOM with simulated transport/origin/crypto and real disposable signature generation/verification, refusal of insecure origin, mismatched scope, bad auth challenge, changed edition manifest, and corrupted downloaded bytes. GLR07F1 also covers server/browser clock offsets of +142 and -300 seconds, malformed and inconsistent expiration fields, server refusal of an expired signed challenge, and read-only resume admission plus same-resource frontend republication. The fixture does not change the deployed script. It is not a live HTTP/browser navigation test.

Opt in to local acceptance:

```powershell
$env:MCEL_GLR07F_LOCAL = '1'
python -m pytest -q -s --confcutdir=tests tests/test_great_library_reference_site.py -k live_local_reference
Remove-Item Env:MCEL_GLR07F_LOCAL
```

Expected `GLR07F PASS_LOCAL_REFERENCE`. Creates a fresh disposable local website, publishes through the canonical publisher, uses a real Chromium browser and a disposable key injected by the test (not a real wallet extension), verifies signed publication and anonymous text retrieval after reload, and removes only its own verified local Compose resources/volumes.

Opt in to remote acceptance with the previously established five `MCEL_WS09D3_*` placement variables, valid Mother registry, and available Docker network capacity:

```powershell
$env:MCEL_GLR07F_REMOTE = '1'
python -m pytest -q -s --confcutdir=tests tests/test_great_library_reference_site.py -k live_remote_reference
Remove-Item Env:MCEL_GLR07F_REMOTE
```

Expected `GLR07F PASS_REMOTE_REFERENCE`. Creates one fresh `glr07f-*` website in the dedicated website-harness environment, checks its verified receipt, uses a Chromium browser with the admitted IP and ordinary TLS validation, and signs and reads a disposable free book. Stops that owned resource after successful verification while retaining its volumes. A failed remote run leaves the resource and report for diagnosis; do not immediately rerun a fresh deployment. Reports are written beneath `runtime/reports/great_library_runtime/<site>/reference-local.json` or `reference-remote.json`. The previously qualified GLR07E resource is not reused or modified.

### Resume an interrupted remote reference test (GLR07F1)

With the same placement variables, set both the exact disposable site ID and latest finished verified receipt ID. For the clock-skew failure in the first remote reference run:

```powershell
$env:MCEL_GLR07F_REMOTE = '1'
$env:MCEL_GLR07F_RESUME_SITE = 'glr07f-e5bc8c2d75644c87'
$env:MCEL_GLR07F_RESUME_RECEIPT = 'a29b61902aee48edb3437a3ef95c43a8'
try {
    python -m pytest -q -s --confcutdir=tests tests/test_great_library_reference_site.py -k live_remote_reference
} finally {
    Remove-Item Env:MCEL_GLR07F_REMOTE,Env:MCEL_GLR07F_RESUME_SITE,Env:MCEL_GLR07F_RESUME_RECEIPT -ErrorAction SilentlyContinue
}
```

The test reuses GLR07E3's read-only receipt admission with the original `reference-remote.json` anchor. It checks placement, ownership, Compose integrity, current live release and runtime identity before saving anything. Only the exact prior reference HTML/CSS/JS and saved receipt revision are admitted; the script is updated using the existing project revision CAS. The normal remote publisher then updates the same resource and verifies the same runtime identity, volume declarations and database/runtime service definitions. If the corrected frontend is already saved and verified, the test skips republication. A changed saved revision, missing receipt, unresolved release or stopped resource fails closed; inspect the latest receipt rather than starting a fresh site. If the script save completed but publishing did not produce a verified receipt, review the saved revision and publication history before continuing; the test does not automatically replay an uncertain release.

The original failure report is preserved. The new `reference-resume-*.json` report records the current receipt/resource and browser results. A successful resume stops the owned resource, retaining volumes. A new disposable publication may be produced on a repeated browser run. This patch updates the reference fixture, not existing arbitrary saved websites; the live resume updates only the explicitly selected disposable reference project. For other saved reference projects, review and save the new JavaScript through Web Studio before republishing.

No production runtime or gateway code is changed. Live Docker and Coolify are not exercised in the patch build environment. Production financial settlement, mixed runtime compositions, runtime upgrades, production wallet compatibility and security/load certification remain outside the reference scope.
