# F3G1B9E — Harness-owned release candidate

The public entry point remains `python -m tools.release_acceptance`. The
F3G1B9D frozen-checkout backend is internal to the ordinary release workflow.
This patch includes F3G1B9D, superseding its separately delivered ZIP. The
F3G1B9C audit-only patch is not required. This is source isolation, not a new
release gate, evidence promotion, component-exclusion policy or publication
authority.

## Normal release workflow (PowerShell)

From the development checkout, invoke the harness directly. F3G1B9F makes
the default first capture include current working source without requiring a
development commit:

```powershell
python -u -m tools.release_acceptance --version 0.1.0 --certify
```

On the first executing invocation, the harness creates an independent detached
checkout from the Git-visible working files, commits only inside that checkout,
verifies its captured bytes and portable source identity, creates the local
`.venv`, installs the candidate's requirements, runs `pip check`, and runs the
existing certification evaluator and selective proof producers there. It prints
the candidate root, commit, manifest digest and report location. Subsequent
invocations reuse the same checkout regardless of changes or commits in the
development checkout. A changed candidate blocks rather than being rebaselined.
The default root is a sibling directory `<development-name>-rc-0.1.0`, e.g.
`C:\Users\subsi\main_computer-rc-0.1.0`. No checkout is created inside the active
repository. An explicit `--candidate-commit` instead selects only a committed
revision and never includes uncommitted changes. A later explicit commit must
match the existing pin; there is no automatic refresh. See
[f3g1b9f-working-source-capture.md](f3g1b9f-working-source-capture.md) for the
precise default source selection and capture guarantees.

The normal certification command does not automatically build a Windows installer
or grant financial, deployment or release approval. Existing gates and explicit
authorization requirements are unchanged.

Optional operations through the same harness:

```powershell
python -m tools.release_acceptance --version 0.1.0 --certify --candidate-status
python -m tools.release_acceptance --version 0.1.0 --certify --prepare-candidate
python -u -m tools.release_acceptance --version 0.1.0 --certify --preflight --preflight-timeout 900
python -u -m tools.release_acceptance --version 0.1.0 --certify --build-installer
python -m tools.release_acceptance --version 0.1.0 --certify --report-only
python -m tools.release_acceptance --version 0.1.0 --certify --write-review-template
```

Status, report-only, review-template and approval never create a candidate or
install dependencies. Status verifies source but does not execute tests. Review
paths are relative to the candidate; external review paths are rejected. Review,
receipts, installer output and reports remain in the candidate. The existing
builder refuses overwriting a release installer. No automatic copying of prior
reports, deployment state, native binaries, credentials or local configuration
occurs. Existing evidence may only be admitted via the existing evidence
validators and operator-reviewed applicability rules. The normal selective
revalidation remains enabled and may run existing permitted producers.

For a deliberately different candidate use `--candidate-root <new sibling path>`
(and optionally `--candidate-commit <revision>`) and use the same root on every
subsequent invocation for that candidate. An existing F3G1B9D checkout can be
selected with the same flag; its environment may be prepared by the harness.
Failed setup is blocking; no previous candidate is silently deleted or replaced.
The environment-ready receipt means requirements installation and pip check
completed, not that the Python binary or installed dependency contents have been
fully attested. Do not modify a candidate's environment during qualification.
If installation fails before the receipt, executing preparation may retry;
a working-source capture that fails before publication cleans up only its own
temporary staging directory. An interrupted capture may leave its exclusive
sibling lock; inspect it before retrying. The explicit committed-source mode
retains its existing incomplete-checkout behavior. No force unlock or removal
of a published candidate is performed.

Default functional inventory (`--version 0.1.0` without `--certify`) and explicit
working-source rehearsal (`--certify --dry-run`) intentionally retain their
original development-checkout semantics. They do not certify a release. Running
`tools.release_diagnosis` directly is still possible for development diagnostics;
use harness `--preflight` or ordinary certification for the frozen candidate.

## Qualification boundary

The selected commit's original source manifest, package validation, proof
validators, approval fingerprint and deployment requirements remain unchanged.
The router verifies candidate source before and after execution and uses the
existing operation lock. It calls the selected checkout's evaluator directly
under that lock to avoid recursive routing. It forwards only parsed existing
certification arguments. This does not independently qualify all shared Python,
Docker, browser, external service, deployment or native artifact dependencies.
Windows installer execution and actual live certification must be exercised in
the target environment. This patch neither introduces component-specific proof
exclusions nor reuses proofs across different frozen candidates automatically.

## Regression qualification

The frozen-checkout tests exercise disposable real Git repositories, a local
Python environment with an empty requirements file, candidate routing, evidence
location, first-run source selection, later development mutations, rejected
candidate mutations, no recursive routing, no implicit approval, and read-only
behavior. They are enrolled in the existing release-critical test slice and
harness instrumentation acceptance suite. No live service or financial proof is
produced by these tests.

```powershell
python -m pytest tests/test_f3g1b9d_release_candidate.py tests/test_release_acceptance.py -q
```
