# NJHE12A2 — Managed gameplay residual installation

Standard current managed NanoJev installs attempt to install three distinct models when HE is enabled (the existing default for non-legacy installs):

| Model ID | Frozen release | Role |
|---|---|---|
| `nanojev-clef` | Existing CLEF champion | Unchanged default |
| `nanojev-he-affine` | `njhe10j2-affine-20261215` | Original HE scorer |
| `nanojev-he-affine-residual` | `njhe12a-gameplay-residual-20261216` | Gameplay-trained HE scorer, research only |

The NJHE12A1 release must first be successfully published to `johnrraymond/NanoJev-HE-Affine-Residual`. A missing or invalid release remains unready and is not advertised. Other models retain their independent readiness. No training shards, GPU training or additional transformer inference are required. The installer downloads the frozen payload through the existing Hugging Face cache; all manifest files and fixed model, residual, parent, source projection, and local encoder identities are checked before use. It verifies exact shared residual fusion; no downloaded Python is executed. The residual and original runtime share the verified encoder and lock when both load. Each holds its own CKKS scorer and independently completes a startup differential. Existing idle activation and source fingerprint mechanisms rebuild and activate the changed managed image; the original flag `MAIN_COMPUTER_NANOJEV_HE_AFFINE=0` disables both optional HE models and legacy mode is unchanged. No paid-worker or marketplace admission is added. CKKS and the local encoder retain the existing local plaintext/key boundary.

## Installation and smoke

From the Main Computer root after publishing the model and applying the patch:

```powershell
$env:MAIN_COMPUTER_NANOJEV_HE_AFFINE = '1'
.\start.bat --nanojev-managed
```

Allow normal managed rebuild/idle activation. Do not force-recreate a running container. Status and catalog:

```powershell
Invoke-RestMethod http://127.0.0.1:9765/control/status | ConvertTo-Json -Depth 8
Invoke-RestMethod http://127.0.0.1:9765/api/models | ConvertTo-Json -Depth 8
python -u -m tools.nanojev_he_residual_smoke --timeout 1200
```

The status exposes `he_affine_residual` separately from `he_affine`. The catalog lists only loaded, ready models. The smoke checks all three IDs and sends encrypted readouts to both pinned affine releases through the managed service. It rejects wrong model identities and clear fallback. It writes `runtime/reports/nanojev-he/NJHE12A2/<timestamp>/report.json`, including actual service receipts and HTTP wall time per readout. Those timings include request/encoding overhead and are not directly comparable to the amortized game scoring timings of NJHE12A.

## Explicit selection

```python
from main_computer.providers.nanojev import NanoJevModelClient
client = NanoJevModelClient(model='nanojev-he-affine-residual')
result = client.score_encrypted([
    {'id':'a','prompt':'Choose A or B. A waits. B travels.','arm':'neutral'}
])
```

The typed operation remains `nanojev.he-affine.encrypted.v1`; model ID, release and exact checkpoint are distinct. This is not a chat model. The original model and CLEF remain unchanged. NJHE12A's measured encrypted inference was 117.39 ms/readout vs 106.17 ms/readout for the original on one matched campaign; no new managed speed claim is made. The actual release download, Docker activation and live CKKS HTTP smoke require a local run. Offline tests use synthetic weights and mocked CKKS for routing only.
