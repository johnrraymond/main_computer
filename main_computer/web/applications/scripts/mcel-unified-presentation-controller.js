/* MCEL unified presentation controller — system-wide operational rollout.
 *
 * All promoted semantic MCEL applications resolve a shared registry policy,
 * then use the same existing Theme, Form, and Chrome laws. Operational mount
 * authority stays separate from presentation: visual failure cannot crash it.
 * The Lab uses the same controller with explicit temporary profile choices.
 */
(function(global) {
  "use strict";
  if (global.McelUnifiedPresentationController) return;

  const schema = "mcel.unified-presentation-controller.v1";
  const owners = new WeakMap();
  const operationalColors = new WeakMap();
  const colorAttempts = new WeakMap();
  const properties = Object.freeze(["theme", "form", "chrome"]);
  const laws = Object.freeze({
    theme: "McelSemanticColorPresentation",
    form: "McelSemanticFormPresentationLaw",
    chrome: "McelSemanticChromePresentationLaw"
  });
  const phases = Object.freeze({theme: "operational-mount", form: "post-mount", chrome: "post-mount"});

  // One user Chrome choice across all MCEL routes on this browser origin.
  // This is a presentation preference only: no app state or server policy is
  // written, and a blocked browser storage API must not block mounting.
  const chromePreferenceKey = "mcel.user.chrome.v1";
  const chromeChoices = Object.freeze(["chrome-tng-side-rails", "chrome-vulcan"]);
  const activeChromeRoots = new Set();
  const chromeContexts = new WeakMap();
  const chromeListeners = new Set();
  let volatileChrome = null;
  const validChrome = value => chromeChoices.includes(value) ? value : null;
  function getPreferredChrome() {
    try {
      return validChrome(global.localStorage?.getItem(chromePreferenceKey)) || volatileChrome;
    } catch (_) { return volatileChrome; }
  }
  function inLabPreviewChild() {
    try {
      return global.parent !== global &&
        /(?:\?|&)mcel_lab_theme_preview=1(?:&|$)/.test(global.location?.search || "") &&
        !!global.parent.document?.getElementById("mcel-lab-app") &&
        !!global.parent.McelUnifiedPresentationController;
    } catch (_) { return false; }
  }
  function notifyChrome(chrome, reason) {
    for (const listener of chromeListeners) {
      try { listener(chrome, reason); } catch (_) { /* Presentation observers cannot break the app. */ }
    }
  }
  function subscribeChromePreference(listener) {
    if (typeof listener !== "function") return () => {};
    chromeListeners.add(listener);
    return () => chromeListeners.delete(listener);
  }
  function replaceChromeReport(root, chrome) {
    const previous = appliedOperational.get(root);
    if (!previous) return;
    const steps={...previous.steps,chrome:"applied"};delete steps.chromeReason;
    const next={...previous,status:properties.every(name=>steps[name]==="applied")?"applied":"partial",profiles:Object.freeze({...previous.profiles,chrome}),steps:Object.freeze(steps)};
    appliedOperational.set(root,next);
    try {global.McelMountSelfTests?.updateMarker(root,"chrome","data-mcel-semantic-chrome");}catch(_){}
    if (global.__mcelPresentationReport === previous) global.__mcelPresentationReport = next;
  }
  // Only the outgoing mount can clean up its treatment.
  function transitionChrome(law,input){
    if(!law?.apply||!law?.unapply)return {status:"refused",reason:"chrome-lifecycle-unavailable",phase:"unapply"};
    let cleanup;try{cleanup=law.unapply(input.root);}catch(error){return {status:"refused",reason:String(error),phase:"unapply"};}
    if(cleanup?.status!=="unapplied")return {status:"refused",reason:cleanup?.reason||"chrome-unapply-failed",phase:"unapply"};
    try{return {...law.apply(input),phase:"apply"};}catch(error){return {status:"refused",reason:String(error),phase:"apply"};}
  }
  function markChromeFailure(root,reason){
    const previous=appliedOperational.get(root);if(!previous)return;
    const next={...previous,status:"partial",steps:Object.freeze({...previous.steps,chrome:"refused",chromeReason:reason})};
    appliedOperational.set(root,next);if(global.__mcelPresentationReport===previous)global.__mcelPresentationReport=next;
  }
  function applyChromePreference(chrome){
    if(inLabPreviewChild()||!activeChromeRoots.size)return {status:"applied",updated:0};
    const law=global.McelSemanticChromePresentationLaw;
    if(!law?.apply||!law?.unapply)return {status:"refused",reason:"chrome-lifecycle-unavailable"};
    const changed=[];
    const invoke=(root,context,profile)=>transitionChrome(law,{root,ir:context.ir,bridge:context.bridge,profile,theme:operationalColorReport(root)?.theme||context.profiles.theme,styleLaw:global.McelLabStyleLaw});
    const succeeded=result=>["applied","unchanged"].includes(result?.status);
    function restore(item){const result=invoke(item.root,item.context,item.previous);if(succeeded(result))replaceChromeReport(item.root,item.previous);else markChromeFailure(item.root,result.reason||"chrome-rollback-failed");return succeeded(result);}
    for(const root of [...activeChromeRoots]){
      const context=chromeContexts.get(root);
      if(!root.isConnected||!context){let result;try{result=law.unapply(root);}catch(error){result={status:"refused",reason:String(error)};}
        if(result?.status!=="unapplied"){const rollbackFailures=changed.reverse().filter(item=>!restore(item)).length;return {status:"refused",phase:"unapply",reason:result?.reason||"detached-chrome-cleanup-failed",rollbackFailures};}
        activeChromeRoots.delete(root);chromeContexts.delete(root);continue;}
      const report=appliedOperational.get(root),previous=report?.profiles?.chrome||root.getAttribute("data-mcel-semantic-chrome")||context.profiles.chrome,target=chrome||context.profiles.chrome;
      if(previous===target&&report?.steps?.chrome==="applied")continue;
      const result=invoke(root,context,target);
      if(!succeeded(result)){markChromeFailure(root,result.reason||"chrome-transition-failed");let rollbackFailures=0;
        if(result.phase==="apply"&&result.rollback!=="refused"&&!restore({root,context,previous}))rollbackFailures++;
        for(const item of changed.reverse())if(!restore(item))rollbackFailures++;
        return {status:"refused",reason:result.reason||result.status||"chrome-transition-failed",phase:result.phase,rollbackFailures};}
      changed.push({root,context,previous});replaceChromeReport(root,target);
    }
    return {status:"applied",updated:changed.length};
  }
  function setPreferredChrome(chrome, reason="user") {
    const choice = validChrome(chrome);
    if (!choice) return {status:"refused",reason:"unsupported-chrome"};
    const result = applyChromePreference(choice);
    if (result.status !== "applied") return result;
    volatileChrome = choice;
    let persisted = false;
    try {
      global.localStorage?.setItem(chromePreferenceKey,choice);
      persisted = !!global.localStorage;
    } catch (_) { /* Private mode / disabled storage: current tab still works. */ }
    notifyChrome(choice,reason);
    return {status:"applied",chrome:choice,persisted,updated:result.updated};
  }
  function cycleChrome() {
    const current = getPreferredChrome() ||
      [...activeChromeRoots].map(root=>root.getAttribute("data-mcel-semantic-chrome"))
        .find(validChrome) || chromeChoices[0];
    return setPreferredChrome(current === chromeChoices[0] ? chromeChoices[1] : chromeChoices[0],
      "keyboard-shortcut");
  }
  function onChromeKeydown(event) {
    if (event.defaultPrevented || event.repeat || event.isComposing ||
        !event.ctrlKey || !event.altKey || event.metaKey || event.shiftKey ||
        String(event.key).toLowerCase() !== "n" || event.getModifierState?.("AltGraph")) return;
    // A Lab preview iframe delegates to its parent so its selector and the
    // actual preview always have the same visual owner.
    let result = null;
    if (inLabPreviewChild()) {
      try { result = global.parent.McelUnifiedPresentationController?.cycleChrome?.(); } catch (_) {}
    }
    result ||= cycleChrome();
    if (result.status === "applied") {
      event.preventDefault();
      event.stopPropagation();
    }
  }
  if (global.document?.addEventListener)
    global.document.addEventListener("keydown",onChromeKeydown,true);
  if (global.addEventListener) global.addEventListener("storage",event=>{
    if (event.key !== chromePreferenceKey) return;
    const choice = validChrome(event.newValue);
    if (event.newValue && !choice) return;
    if(applyChromePreference(choice).status!=="applied")return;
    volatileChrome = choice;
    notifyChrome(choice,"storage-sync");
  });

  function refused(reason) {
    return Object.freeze({schema, status: "refused-no-op", reason, applied: false});
  }
  function validProfiles(profiles) {
    return !!profiles && typeof profiles === "object" &&
      properties.every(key => typeof profiles[key] === "string" &&
        new RegExp("^" + key + "-[a-z0-9]+(?:-[a-z0-9]+)*$").test(profiles[key]));
  }
  function prepare({root, appId, profiles, rolloutEnabled = false, surface = "deployed"} = {}) {
    if (!root || root.nodeType !== 1 || !root.ownerDocument)
      return refused("mounted-root-required");
    if (typeof appId !== "string" || !/^[a-z][a-z0-9-]*$/.test(appId))
      return refused("canonical-app-id-required");
    if (!validProfiles(profiles)) return refused("resolved-profiles-required");
    if (surface !== "deployed" && surface !== "lab") return refused("unknown-surface");

    const prior = owners.get(root);
    if (prior && prior.appId !== appId)
      return refused("root-already-owned-by-other-application");
    if (prior && prior.surface !== surface)
      return refused("root-already-owned-by-other-surface");
    // Each selection is a read-only plan.  Re-preparing cannot re-style or
    // remount anything, and a changed registry policy simply replaces the plan.
    if (prior && prior.surface === surface && prior.rolloutEnabled === (rolloutEnabled === true) &&
        properties.every(key => prior.profiles[key] === profiles[key])) return prior;

    const frozenProfiles = Object.freeze(Object.fromEntries(properties.map(key => [key, profiles[key]])));
    const steps = Object.freeze(properties.map(property => Object.freeze({
      property, profile: frozenProfiles[property], law: laws[property], phase: phases[property],
      // The existing Color Law is now executed by the shared controller.
      // This prepared registry selection still cannot override its palette.
      stage2Action: property === "theme" ? "existing-color-delegated" : "deferred"
    })));
    const plan = Object.freeze({schema, status: "prepared-no-op", appId, surface,
      profiles: frozenProfiles, rolloutEnabled: rolloutEnabled === true,
      steps, applied: false, executionAvailable: false});
    owners.set(root, plan);
    return plan;
  }
  function inspect(root) {
    return owners.get(root) || null;
  }
  function release(root) {
    if (!root) return false;
    const hadOwner = owners.has(root);
    const previous=appliedOperational.get(root);
    if(!hadOwner&&!previous&&!operationalColors.has(root)&&!colorAttempts.has(root))return false;
    // Revoke the root before cleanup. One failed optional visual law must not
    // prevent the others (or the operational runtime) from being disposed.
    appliedOperational.delete(root);
    activeChromeRoots.delete(root);
    chromeContexts.delete(root);
    owners.delete(root);
    colorAttempts.delete(root);
    if(previous && global.__mcelPresentationReport===previous)
      delete global.__mcelPresentationReport;
    for(const [name,cleanup] of [
      ["registry",()=>global.McelApplicationPresentationRegistry?.release?.(root)],
      ["diagnostics",()=>global.McelMountSelfTests?.release(root)],
      ["icons",()=>global.McelSemanticIconCore?.release?.(root)],
      ["chrome",()=>{const law=global.McelSemanticChromePresentationLaw;if(!law?.unapply)return law?.clear?.(root);const result=law.unapply(root);if(result.status!=="unapplied")throw Error(result.reason);}],
      ["form",()=>global.McelSemanticFormPresentationLaw?.clear?.(root)],
      ["theme",()=>releaseOperationalColor(root)]
    ]) try {cleanup();} catch(error) {global.console?.warn?.("MCEL presentation release failed: "+name,error);}
    return hadOwner;
  }

  // One operational Color Law owner, regardless of which MCEL application
  // supplied the canonical IR. Validation remains before DOM mutation.
  function validateOperationalColor(input) {
    const law = global.McelSemanticColorPresentation;
    return law?.validate?.(input) || null;
  }
  function mountOperationalColor(input = {}) {
    const root = input.root;
    if (!root || root.nodeType !== 1) return refused("mounted-root-required");
    const previous = operationalColors.get(root);
    if (previous) return previous;
    const law = global.McelSemanticColorPresentation;
    const result = law?.mount ? law.mount(input) : refused("color-law-unavailable");
    colorAttempts.set(root,result);
    if (result?.status === "applied") operationalColors.set(root, result);
    return result;
  }
  function releaseOperationalColor(root) {
    const current = root && operationalColors.get(root);
    if (!current) return false;
    operationalColors.delete(root);
    current.unmount?.();
    return true;
  }

  function refreshOperationalColor(root, changes) {
    const result=operationalColors.get(root)?.refresh?.(changes) || null;
    try {global.McelMountSelfTests?.refresh(root,"theme",result);}catch(_){}
    return result;
  }
  function operationalColorReport(root) {
    return operationalColors.get(root)?.report?.() || null;
  }
  function setOperationalColorTheme(root, theme, palette) {
    return operationalColors.get(root)?.setTheme?.(theme, palette) ||
      {status:"legacy-unmigrated"};
  }

  // Stage 3: one canonical registry-selected execution path for ALL MCEL
  // operational applications. Native semantics and shared laws are the only
  // inputs; neither app names nor app CSS select a presentation treatment.
  const appliedOperational = new WeakMap();
  function applyOperationalPresentation({root, ir, composition=null, appId, profiles, readState=null} = {}) {
    const effectiveProfiles = {...profiles, chrome:getPreferredChrome() || profiles?.chrome};
    const previous=appliedOperational.get(root);
    if(previous) {
      if(previous.appId!==appId)return refused("root-already-owned-by-other-application");
      if(properties.every(key=>previous.profiles[key]===effectiveProfiles[key]))return previous;
      return refused("presentation-already-mounted");
    }
    const policy = prepare({root,appId,profiles:effectiveProfiles,rolloutEnabled:true,surface:"deployed"});
    if (policy.status !== "prepared-no-op") return policy;
    const canonicalBridge = global.McelSemanticPresentationBridge;
    let observation=null;
    const bridge = canonicalBridge && Object.freeze({
      observeRuntimePresentationTargets:input => {
        const observed=canonicalBridge.observeRuntimePresentationTargets({...input,composition});
        observation=observed;return observed;
      }
    });
    const styleLaw = global.McelLabStyleLaw;
    const statuses = {};
    const color = operationalColorReport(root) || colorAttempts.get(root);
    statuses.theme = color?.status === "applied" ? "applied" : "refused";
    if(statuses.theme!=="applied")statuses.themeReason=color?.reason || global.__mcelPresentationDiagnostic?.reason || "Theme did not mount";
    const finish=report=>{
      appliedOperational.set(root,report);
      try {global.McelMountSelfTests?.record(root,appId,report,observation?.targets||[]);}catch(_){}
      return report;
    };
    if (!bridge || !styleLaw) {
      statuses.form = "refused"; statuses.chrome = "refused";
      return finish({schema,status:"partial",appId,profiles:effectiveProfiles,steps:statuses,reason:"presentation-laws-unavailable"});
    }
    try {
      const result=global.McelSemanticFormPresentationLaw?.apply({
        root,ir,bridge,profile:effectiveProfiles.form,bindingModel:"operational-runtime"});
      statuses.form=result?.status === "applied-in-isolated-lab-frame" ? "applied" : "refused";
      if (statuses.form !== "applied") statuses.formReason=result?.reason || result?.status;
    } catch (error) { statuses.form="refused"; statuses.formReason=String(error); }
    try {
      const result=global.McelSemanticChromePresentationLaw?.apply({
        root,ir,bridge,profile:effectiveProfiles.chrome,theme:effectiveProfiles.theme,styleLaw});
      statuses.chrome=["applied","unchanged"].includes(result?.status) ? "applied" : "refused";
      if(statuses.chrome !== "applied") statuses.chromeReason=result?.reason || result?.status;
    } catch (error) { statuses.chrome="refused"; statuses.chromeReason=String(error); }
    // Icons are a core semantic resource, not another Theme/Form/Chrome law.
    // Failure is isolated from the three presentation authorities and mount.
    let icons={status:"unavailable",reason:"semantic-icon-core-unavailable"};
    try {
      icons=global.McelSemanticIconCore?.mount?.({root,ir,bridge,profiles:effectiveProfiles,readState}) || icons;
    } catch(error) {icons={status:"unavailable",reason:String(error)};}
    const status = properties.every(name => statuses[name] === "applied") ? "applied" : "partial";
    const report={schema,status,profiles:Object.freeze({...effectiveProfiles}),steps:Object.freeze(statuses),appId,iconCore:icons,
      ...(status!=="applied"?{diagnostics:[...new Set([...(observation?.diagnostics||[]),
        ...(color?.details||[]).map(x=>`${x.id||"Theme"}: ${x.reason||"unresolved"}`)])]}:{})};
    if (global.McelSemanticChromePresentationLaw?.unapply) {
      chromeContexts.set(root,{ir,bridge,profiles:{...profiles}});
      activeChromeRoots.add(root);
    }
    return finish(report);
  }
  function operationalReport(root) {return appliedOperational.get(root)||null;}
  // A region-only semantic host (e.g. the canonical notebook) uses the same
  // controller and laws. This adapter binds existing source region IDs to the
  // operational Color/Shape/Material laws without inventing new intent data.
  function applyNativePresentation({root,ir,appId,profiles} = {}) {
    if (ir?.schema !== "mcel.application-ir.v1" || !root?.ownerDocument || !root.isConnected)
      return refused("canonical-native-semantic-root-required");
    if(ir.application?.appId!==appId)return refused("native-application-identity-mismatch");
    const existing=appliedOperational.get(root);
    if(existing)return applyOperationalPresentation({root,ir,appId,profiles});
    const regions=ir.surfaces?.[0]?.interfaceIntent?.regions;
    if (!Array.isArray(regions) || !regions.length || (ir.surfaces?.[0]?.nodes || []).length)
      return refused("region-only-semantic-host-required");
    const elements=[];
    for (const region of regions) {
      const hits=[...(root.getAttribute("data-mcel-region-id")===region.id?[root]:[]),
        ...[...root.querySelectorAll('[data-mcel-region-id]')].filter(element=>
          element.getAttribute('data-mcel-region-id')===region.id)];
      if(hits.length!==1)return refused("missing-source-bound-region:"+region.id);
      elements.push([hits[0],region.id]);
    }
    const policy=prepare({root,appId,profiles,rolloutEnabled:true,surface:"deployed"});
    if(policy.status!=="prepared-no-op")return policy;
    for(const [element,id] of elements) element.setAttribute('data-mcel-region',id);
    // Same Color Law inference and common controller used by operational IR.
    const color=mountOperationalColor({root,ir,law:global.McelLabStyleLaw,
      theme:profiles.theme,inference:true});
    if(color.status!=="applied"){
      const report={schema,status:"partial",appId,profiles:{...profiles},
        steps:{theme:"refused",form:"refused",chrome:"refused"},reason:color.reason||color.status};
      appliedOperational.set(root,report);
      try{global.McelMountSelfTests?.record(root,appId,report);}catch(_){}
      return report;
    }
    return applyOperationalPresentation({root,ir,appId,profiles});
  }


  // Lab and deployed roots share controller ownership. Lab preview is an
  // explicit request (not registry rollout); dispatch preserves the existing
  // Theme → Form → Chrome timing and each law's return contract.
  function labOwner(input) {
    const plan = prepare({root:input.root, appId:input.appId,
      profiles:input.profiles, rolloutEnabled:false, surface:"lab"});
    return plan.status === "prepared-no-op" ? null : plan;
  }
  function applyLabTheme(input = {}) {
    const refusedPlan = labOwner(input);
    if (refusedPlan) return refusedPlan;
    const law = global.McelSemanticThemePreview;
    if (!law?.apply) return refused("theme-preview-law-unavailable");
    return law.apply({root:input.root, ir:input.ir, bindingModel:input.bindingModel,
      bridge:input.bridge, styleLaw:input.styleLaw, theme:input.theme,
      tokens:input.tokens});
  }
  function applyLabForm(input = {}) {
    const refusedPlan = labOwner(input);
    if (refusedPlan) return refusedPlan;
    const law = global.McelSemanticFormPresentationLaw;
    if (!law?.apply) return refused("form-law-unavailable");
    return law.apply({root:input.root, ir:input.ir, bridge:input.bridge,
      bindingModel:input.bindingModel, profile:input.profile});
  }
  function applyLabChrome(input = {}) {
    const refusedPlan = labOwner(input);
    if (refusedPlan) return refusedPlan;
    const law = global.McelSemanticChromePresentationLaw;
    if (!law?.apply) return refused("chrome-law-unavailable");
    return transitionChrome(law,{root:input.root,ir:input.ir,bridge:input.bridge,profile:input.profile,theme:input.theme,styleLaw:input.styleLaw});
  }

  Object.defineProperty(global, "McelUnifiedPresentationController", {
    value: Object.freeze({schema, prepare, inspect, release,
      validateOperationalColor, mountOperationalColor, refreshOperationalColor,
      operationalColorReport, setOperationalColorTheme, releaseOperationalColor,
      applyLabTheme, applyLabForm, applyLabChrome,
      chromePreferenceKey, getPreferredChrome, setPreferredChrome, cycleChrome,
      subscribeChromePreference,
      applyOperationalPresentation, applyNativePresentation, operationalReport}),
    writable: false, configurable: false
  });
})(window);
