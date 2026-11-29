/* This page runs on the unprivileged Document Server origin, never MC's origin. */
(() => {
  "use strict";
  const hosts = new Set(["dev.main-computer.localhost", "unleashed.main-computer.localhost", "debug.main-computer.localhost", "safe.main-computer.localhost"]);
  const params = new URLSearchParams(location.hash.slice(1));
  const parentOrigin = params.get("parent"), channel = params.get("channel");
  let origin;
  try { origin = new URL(parentOrigin); } catch { return; }
  if (window.parent === window || location.protocol !== "https:" || location.hostname !== "onlyoffice.main-computer.localhost" ||
      origin.protocol !== "https:" || !hosts.has(origin.hostname) || origin.origin !== parentOrigin || !/^[a-f0-9-]{36}$/.test(channel || "")) return;
  let editor = null, configured = false, documentReady = false, disposed = false, workbookDispose = null;
  function tell(type, extra = {}) { if (!disposed) window.parent.postMessage({type, channel, ...extra}, parentOrigin); }
  function dispose() {
    disposed = true;
    documentReady = false;
    if (workbookDispose) workbookDispose();
  }
  window.addEventListener("pagehide", dispose, {once:true});
  window.addEventListener("message", event => {
    const msg = event.data;
    if (disposed || event.origin !== parentOrigin || event.source !== window.parent || !msg || msg.channel !== channel) return;
    if (msg.type === "mc-oo-config" && !configured) {
      configured = true;
      try {
        if (!msg.config || !msg.config.document || !msg.config.editorConfig || typeof msg.config.token !== "string") throw Error("Missing signed editor configuration");
        if (!window.DocsAPI || typeof window.DocsAPI.DocEditor !== "function") throw Error("Document Server API not available");
        if (!window.McelOnlyOfficeWorkbookHost || typeof window.McelOnlyOfficeWorkbookHost.install !== "function") throw Error("WORKBOOK_CAPABILITY_MODULE_UNAVAILABLE");
        const writable = msg.config.document.permissions?.edit === true && msg.config.editorConfig.mode === "edit";
        // Document ready is published only after the capability listener is installed.
        let readyEvent = false;
        function admitReady() {
          if (!disposed && readyEvent && workbookDispose && !documentReady) {
            documentReady = true;
            tell("mc-oo-document-ready");
          }
        }
        const config = {...msg.config, events: {
          onAppReady() { tell("mc-oo-app-ready"); },
          onDocumentReady() { readyEvent = true; admitReady(); },
          onError() { documentReady = false; tell("mc-oo-error", {message: "Document Server reported an editor error"}); }
        }};
        editor = new DocsAPI.DocEditor("editor", config);
        workbookDispose = window.McelOnlyOfficeWorkbookHost.install({
          editor, origin:parentOrigin, channel,
          isReady:() => documentReady && !disposed,
          canWrite:() => writable && documentReady && !disposed
        });
        admitReady();
      } catch (e) { documentReady = false; tell("mc-oo-error", {message: String(e.message || e)}); }
    }
  });
  tell("mc-oo-host-ready");
})();
