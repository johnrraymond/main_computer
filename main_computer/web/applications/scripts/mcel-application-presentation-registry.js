/* MCEL application presentation registry — policy-to-controller handoff.
 * Shared MCEL hosts pre-load the controller and all presentation laws.
 * The registry determines defaults and sparse per-app overrides, not styling.
 */
(function(global) {
  "use strict";
  if (global.McelApplicationPresentationRegistry) return;
  const connections=new WeakMap();
  function release(root) {
    const state=connections.get(root);
    if(!state)return false;
    connections.delete(root);
    if(state.timer!==null)global.clearTimeout(state.timer);
    global.removeEventListener("pagehide",state.onExit);
    return true;
  }
  function connect(request) {
    try {
      const node = global.document.getElementById("mcel-application-presentation-selection");
      const selection = JSON.parse(node?.textContent || "null");
      const appId = request?.appId;
      const root = global.document.getElementById(request?.rootId);
      if (!root || !selection || selection.schema !== "mcel.presentation-selection.v1" ||
          selection.appId !== appId || !selection.eligible || !selection.profiles) {
        return Object.freeze({status: "registry-unavailable", appId: appId || null});
      }
      // Stage 2 does not change the original mount.  It only prepares a
      // shared lifecycle record for Theme, Form, and Chrome.  If the optional
      // controller is missing/refuses, the successful app mount is unaffected.
      let coordination = null;
      try {
        coordination = global.McelUnifiedPresentationController?.prepare({
          root, appId: selection.appId, profiles: selection.profiles,
          rolloutEnabled: selection.rolloutEnabled === true, surface: "deployed"
        });
      } catch (_) { /* Optional preparation never blocks an app. */ }
      const controller=global.McelUnifiedPresentationController;
      let report=controller?.operationalReport?.(root)||null;
      if (selection.rolloutEnabled && !report &&
          !root.hasAttribute("data-mcel-semantic-operational") &&
          typeof global.McelUnifiedPresentationController?.applyNativePresentation === "function") {
        for (const node of global.document.querySelectorAll('script[type="application/json"]')) {
          try {
            const ir=JSON.parse(node.textContent||"null");
            if (ir?.schema === "mcel.application-ir.v1" && ir.application?.appId===appId) {
              report=controller.applyNativePresentation({root,ir,appId,profiles:selection.profiles});
              global.__mcelPresentationReport=report;
              break;
            }
          } catch (_) { /* Not a canonical application IR; ignore. */ }
        }
      }
      if(selection.rolloutEnabled===true && (report||root.hasAttribute('data-mcel-semantic-operational')) && !connections.has(root)){
        const state={timer:null,onExit:event=>{
          if(!event.persisted){
            release(root);
            controller?.release?.(root);
          }
        }};
        connections.set(root,state);
        global.addEventListener("pagehide",state.onExit);
        if(global.McelMountSelfTests)try{
          global.McelMountSelfTests.postMount(root,appId,report);
          state.timer=global.setTimeout(()=>{
            state.timer=null;
            try{if(connections.get(root)===state&&root.isConnected)global.MCELDiagnosticsCounterWidget?.mountSelfTests(appId,root);}catch(_){}
          },0);
        }catch(_){}
      }
      return Object.freeze({
        status: report?.status || "resolved-no-op",
        appId: selection.appId,
        profiles: Object.freeze({...selection.profiles}),
        rolloutEnabled: selection.rolloutEnabled === true,
        controllerStatus: coordination?.status || "controller-unavailable",
        applied: report?.status === "applied",
        application: report
      });
    } catch (error) {
      return Object.freeze({status: "registry-unavailable", reason: String(error)});
    }
  }
  Object.defineProperty(global, "McelApplicationPresentationRegistry", {
    value: Object.freeze({connect,release}), writable: false, configurable: false
  });
})(window);
