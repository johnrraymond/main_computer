# LRA03C1B — Inference defaults qualification

This patch corrects seven environment-isolated configuration tests in `tests/test_router.py` by supplying an explicit workspace. No production settings, admission rules, or authorization paths change.

## Observed LRA03C1A regression run

The Windows run was interrupted after 27 failures, 20 passes and 14 passing subtests. The reported failure groups were nine Worker contract/fixture failures, ten Hub market/fixture failures, one Hub connection identity failure and seven configuration tests unable to resolve a home directory after clearing the environment. The first twenty failures are outside this fixture correction; pre-patch reproduction is still required before classifying them as pre-existing. Do not treat this record or a focused test pass as release certification.

## Focused qualification

Run the existing defaults, explicit override and configuration tests, not the full legacy Hub suite. A live local model smoke remains separate from configuration qualification. No paid requests or live Hub operations are necessary for this test correction.
