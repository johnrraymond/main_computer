# NJHE11DEF/G — Optional managed encrypted affine engine

The NJHE11ABC isolated service passed its actual Docker/Hugging Face/CKKS
smoke. This patch adds a configuration choice to the existing managed
service and a research-only optional service transport for headless games.
CLEF champion remains the default; no game, inference coefficients, release,
or previously qualified research engine is changed.

## Enable and qualify the managed service

From the Main Computer repository root, with no jobs using the isolated lab:

```powershell
docker compose -f docker-compose.nanojev-he-lab.yml stop nanojev
$env:MAIN_COMPUTER_NANOJEV_HE_AFFINE = "1"
.\start.bat --nanojev-managed
```

The flag is read by the existing bootstrap and lifecycle processes at startup.
The same Compose project, container, cache, public manager port 9765 and
backend port 9766 are used. `managed-1` selects the tested Ubuntu HE base;
`managed-0` (the default) selects the original Debian CLEF base. Both target
`main-computer/nanojev:managed-v2`. The build fingerprint binds the mode and,
when enabled, the actual frozen encoder source. A mode switch is a managed
image update, not hot-swapping a model mid-request. The existing idle-image
activation protocol remains the authority; do not force-recreate a running
container. Image rebuild is required on the first switch; Docker may reuse
cached layers. Optional HE startup is given at least 900 seconds to account
for cold caches, key generation and self-check. If the optional runtime fails,
CLEF can remain ready and the catalog will omit HE-Affine. Check status:

```powershell
Invoke-RestMethod http://127.0.0.1:9765/control/status | ConvertTo-Json -Depth 8
```

After bootstrap is ready (or pending safe activation), exercise the normal
manager endpoint, not the isolated lab:

```powershell
python -u tools/nanojev_he_affine_smoke.py --port 9765 --timeout 1200
```

`/control/status` reports `he_affine_enabled` and independent HE readiness.
`/api/models` lists only loaded/ready models. First API use can wake the
container. This is a local research service; the HE operation receives
plaintext prompts and holds secret keys locally. It is not advertised as
Hub marketplace capacity. Clear inference is not an API operation or fallback.
To return to CLEF-only, set the flag to `0` and restart with ordinary managed
startup. Offline mode may be set using `HF_HUB_OFFLINE=1` before container
creation, provided the cache has been verified; changing an environment
variable does not reconfigure an already-created container.

## Shared client

```python
from main_computer.providers.nanojev import NanoJevModelClient
client = NanoJevModelClient(model='nanojev-he-affine')
reply = client.score_encrypted([
    {'id': 'a', 'prompt': 'Choose A or B. A waits. B travels.', 'arm': 'plus'}
])
```

The client checks the actual catalog, release identity, exact checkpoint
receipt, row identity/order, finite signed margins, CKKS execution and zero
clear fallbacks/backbone forwards. `solve` accepts the existing typed
`nanojev.he-affine.encrypted.v1` operation. Explicit manifest pinning is
available through `score_encrypted(..., checkpoint_sha256=...)`.

## NJHE11G — headless backend comparison

From `nanojev` with the existing research Python (`$py`):

```powershell
& $py -u docker/njhe10i/published_bakeoff.py --backend service --turns 1
& $py -u docker/njhe10i/published_bakeoff.py --backend both --turns 3
```

`--backend standalone` (default) retains the existing J2 persistent OpenFHE
worker; `--backend service` uses the shared managed client; `both` compares
both against one clear reference. `engine_bakeoff.py` itself is untouched,
including the original native and quadratic experiments. The new entrypoint
is a narrow frozen-release comparison, reusing SC27M's original game runner,
selector, phase/scale/channel/orientation/directional contract and replay
authority. It uses the exact locally staged J3 release under
`runtime/reports/nanojev-he/releases/njhe10j2-affine-20261215/payload` (or
`--release`), validates its published hashes and original donor identity, and
never recalibrates. The default seed is a fresh 62028812. The service backend
must match that exact release manifest; it never silently uses standalone or
clear scoring. It batches actual prompts into the existing 128-readout API
limit. Service request/response overhead is included in inference wall time;
server-side timing is separately summed. Each world has independent native
replay receipts. After gameplay, every scored prompt is compared to the
same frozen clear function, including any differing trajectories. Reports go
to `runtime/reports/nanojev-he/NJHE11G/`. Completion is not production admission
or a guarantee of zero divergence. No HUD or game source changes.

## Local validation boundary

Focused tests and available existing regressions: 75 passed, one OpenFHE
test skipped, three old lifecycle smoke-source tests excluded because their
script is absent from the supplied repository snapshot. The separate old
provider-local test module cannot be collected because its smoke script is
also absent. The actual SC27M Fast-3 profile imports and reports 54 readouts.
Real managed image build, HTTP/CKKS through Docker and complete game replay
require local acceptance. This patch was prepared against the December 14
repository export plus the exact NJHE11ABC patch; source drift must be
reconciled rather than forced.
