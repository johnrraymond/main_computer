# NJHE11ABC — Verified release and resident encrypted affine inference

Scope: NJHE11A and NJHE11C, with NJHE11B restricted to the internal startup
numerical oracle. A minimal registration into the existing model dispatcher
and inference envelope is included so that the resident engine is testable.
The managed lifecycle/client cutover and service-based game acceptance are
subsequent phases. The current CLEF champion, its operations, default managed
Compose configuration, and game sources are unchanged.

## Prerequisites and operation

Apply NJHE10J3 and publish its exact release first. The loader independently
checks the frozen model and projection hashes, pinned local research encoder,
release manifest, release schema, pinned upstream Qwen revision and file
hashes, feature contract and donor identity. HF cache downloads are managed
by huggingface_hub; `HF_HUB_OFFLINE=1` only admits verified cached files.
The actual HF commit is recorded; the fixed tag is not trusted alone.
No downloaded Python modules are executed. The opt-in image copies the exact
NJHE10I local `nanojev/docker/njhe10i/rewrite.py`; a changed hash prevents
admission. It loads only Qwen's input embedding and tokenizer, not a Qwen
transformer instance. All previous research files are left untouched.

`nanojev.he-affine.encrypted.v1` is the only exposed affine operation.
It consumes an existing `nanojev.inference-request.v1` envelope with the
manifest hash from `/api/models`. Its `input` is `{"readouts":[{"id":"q1",
"prompt":"Choose A or B. A preserves supplies. B spends supplies.",
"arm":"neutral"}]}`. Arms are neutral, plus and minus; callers supply the
original orientation and temporal-channel prompts. There is no probability
fabrication or general text generation. Raw margins are A minus B. A request
may contain up to 128 readouts. A single resident lock serializes OpenFHE
operations. The fixed CKKS security profile, ring dimension, packed block
reduction, directional weights and input features match J2. Each request is
actually encrypted, evaluated and decrypted. Context/keys persist for the
runtime lifetime. A failure returns an error and removes the failed optional
engine from discovery; CLEF is independently discoverable. No clear fallback.
The internal clear oracle runs only during initialization, on two prompts
and all three arms. It checks the previous numerical tolerance and does not
produce served outputs. No claim of general model or production qualification.

The service receives plaintext prompts and holds the decryption key. This
is local experimental HE execution, not confidentiality from the service
operator or a distributed untrusted-worker privacy protocol.

## Isolated acceptance

The existing managed image uses Debian Bookworm. The tested OpenFHE 1.5.1
Python wheel targets Ubuntu 24.04/Python 3.12, so this patch preserves the
default base and adds an explicit `he-base` build variant. Do not install the
Ubuntu wheel into Bookworm. The ordinary managed image still uses `clef-base`
and does not install OpenFHE. The acceptance Compose file uses a different
image tag, container name, localhost port and cache volume; it does not
change or stop the managed service. It is the same service/dispatcher, not
an additional permanent service. It can require enough GPU memory for a
second CLEF instance; if necessary, arrange an idle shutdown of the managed
instance through its usual controls first. Initial build/download may require
substantial disk space, bandwidth and time. Use normal Docker Desktop Linux
containers and BuildKit. From repository root:

```powershell
docker compose -f docker-compose.nanojev-he-lab.yml up -d --build --wait --wait-timeout 1200
python -u tools/nanojev_he_affine_smoke.py
```

If readiness fails, inspect:

```powershell
docker compose -f docker-compose.nanojev-he-lab.yml logs --tail 100 nanojev
```

The smoke checks both model entries, exact artifact identity, startup
self-check, six real directional/mirrored readouts twice, repeat numerical
agreement, and rejection of invalid checkpoint or clear operation. It writes
`runtime/reports/nanojev-he/NJHE11ABC/run-*/report.json`. On completion, stop
only the isolated lab (preserves image/cache):

```powershell
docker compose -f docker-compose.nanojev-he-lab.yml stop nanojev
```

Local patch verification: 42 Python tests passed, 1 actual OpenFHE test
skipped in the patch environment because OpenFHE/Docker are unavailable.
The real HF fetch, Ubuntu/CUDA image build, resident CKKS smoke, offline
restart, and full service-based game comparison remain local acceptance.
The patch is based on the supplied December 14 repository export; any newer
changes to the three modified files must be reconciled before application.
