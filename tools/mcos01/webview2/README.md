# MCOS01K WebView2 composition test

Execution ONLY inside Windows Sandbox or a checkpointed Hyper-V VM.
Never on the real host desktop.

Build (container):
  docker build -f Dockerfile.webview2 -t mcos01k-build .
  docker run --rm -v ${PWD}:/out mcos01k-build

Run (Sandbox): double-click mc_webview2_sandbox.wsb, or:
  WindowsSandbox.exe mc_webview2_sandbox.wsb

Success: window shows page slot box covered by producer visual;
mc_webview2_test.log contains RootVisualTarget bound + slot bind forced from JS.
