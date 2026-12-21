# Muse Canon MCEL app

Rewrite of hand-rolled canon seat v27-v45. Operations first, oracle in
tools/mcel_muse_canon_layout_oracle.py, fixture in
tools/fixtures/mcel/muse-canon/design.yaml. Nav rule: Muse Canon heading
with Deterministic / API key (actual Muse) / Fallback Ollama directly
under it, above Stateful Chat, other nav untouched. Click mode starts
test, queues pending mode. Source assumed/canon/fallback/rag never
blurred. API key masked, never echoed. Host operations are stubs;
dev-loop scenario next. Not admitted production.
