/* MCEL lifecycle self-tests: observational, no capability calls or repair.
 * The presentation test consumes Law outcomes and their existing source bindings.
 * No periodic polling, computed style, geometry, or subtree-wide observer. */
(function(global){
  'use strict';
  if(global.McelMountSelfTests)return;
  const tests=new Map(), mounts=new WeakMap();
  const laws=['theme','form','chrome'];
  const schema='mcel.mount-selftest.v1';
  const safe=value=>String(value??'').slice(0,400);
  function register(id,check){
    if(tests.has(id)||typeof check!=='function')throw Error('Duplicate/invalid MCEL mount self-test');
    tests.set(id,check);
  }
  register('presentation',context=>{
    const {root,report,bindings,markers}=context;
    const failed=[];
    for(const law of laws){
      const step=report?.steps?.[law];
      if(step!=='applied')failed.push({law,status:step||'not-verified',
        reason:safe(report?.steps?.[law+'Reason']||report?.reason||'Law did not report successful application')});
    }
    const missing=bindings.filter(b=>!root.contains(b.element)||b.element.getAttribute(b.attribute)!==b.id)
      .map(b=>b.id);
    const removedMarkers=markers.filter(m=>root.getAttribute(m.attribute)!==m.value);
    // A historical successful Law result is not proof of a still-bound surface.
    if(missing.length)for(const law of laws)if(!failed.some(f=>f.law===law))
      failed.push({law,status:'binding-invalid',reason:'Previously verified semantic region binding lost'});
    for(const marker of removedMarkers)if(!failed.some(f=>f.law===marker.law))
      failed.push({law:marker.law,status:'binding-invalid',reason:'Law application marker removed or changed: '+marker.attribute});
    const diagnostics=[...new Set([...(report?.diagnostics||[]).map(safe),
      ...missing.map(id=>'Region '+id+': previously verified binding is missing')])].slice(0,40);
    return {status:failed.length?'fail':'pass',failed,diagnostics};
  });
  function publish(context,id,result,phase){
    const previous=context.results.get(id);
    const signature=JSON.stringify([result.status,result.failed,result.diagnostics]);
    if(previous?.signature===signature)return;
    const recovered=previous?.report.status==='fail'&&result.status==='pass';
    const report=Object.freeze({schema,appId:context.appId,test:id,phase,
      timestamp:new Date().toISOString(),...result,recovered});
    context.results.set(id,{signature,report});
    if(result.status==='fail'||recovered){
      context.history.push(report);
      if(context.history.length>24)context.history.shift();
    }
    try{
      if(result.status==='fail')global.console?.error?.('[MCEL SELFTEST:'+id.toUpperCase()+'] '+context.appId+' '+phase+' FAIL — '+
        result.failed.map(f=>f.law+': '+f.status+' ('+f.reason+')').join('; ')+
        (result.diagnostics.length?' — '+result.diagnostics.join('; '):''),report);
      else if(recovered)global.console?.info?.('[MCEL SELFTEST:'+id.toUpperCase()+'] '+context.appId+' '+phase+' RECOVERED',report);
      global.MCELDiagnosticsCounterWidget?.publishMountSelfTests?.(context.root,snapshot(context.root));
    }catch(_){/* Reporting cannot interrupt an application. */}
  }
  function run(context,phase){
    if(mounts.get(context.root)!==context||!context.root.isConnected)return;
    for(const [id,check] of tests){
      try{publish(context,id,check(context),phase);}
      catch(error){publish(context,id,{status:'fail',failed:[{law:id,status:'check-error',reason:safe(error?.message)}],diagnostics:[]},phase);}
    }
  }
  function schedule(context,phase){
    if(context.pending!==null)return;
    context.pending=global.setTimeout(()=>{
      context.pending=null;
      try{run(context,phase);if(mounts.get(context.root)===context)watch(context);}catch(_){/* diagnostic-only */}
    },0);
  }
  function watch(context){
    // Only observe direct parent/ancestor edges of canonical regions and the
    // few Law markers. Never observe editor internals, text or arbitrary attributes.
    if(!global.MutationObserver||!context.root.isConnected)return;
    context.observer?.disconnect();
    const edges=new Map(), add=(el,options)=>edges.set(el,{...edges.get(el),...options});
    const root=context.root;
    add(root,{attributes:true,attributeFilter:context.markers.map(m=>m.attribute),childList:true});
    const canonical=new Set([root]);
    for(const binding of context.bindings){
      const el=binding.element;
      if(!root.contains(el))continue;
      canonical.add(el);add(el,{attributes:true,attributeFilter:[binding.attribute]});
      for(let parent=el.parentElement;parent&&root.contains(parent);parent=parent.parentElement){
        canonical.add(parent);add(parent,{childList:true});if(parent===root)break;
      }
    }
    // Root may itself be a native semantic region. Preserve its marker filter.
    const rootOptions=edges.get(root);
    rootOptions.attributeFilter=[...new Set([...rootOptions.attributeFilter,...context.markers.map(m=>m.attribute)])];
    context.observer=new global.MutationObserver(records=>{
      for(const record of records){
        if(record.type==='attributes'||[...record.removedNodes,...record.addedNodes].some(el=>canonical.has(el)||context.bindings.some(b=>b.element===el)||(el.nodeType===1&&el.hasAttribute('data-mcel-region')))){
          schedule(context,'recomposition');break;
        }
      }
    });
    for(const [element,options] of edges){
      if(options.attributes&&!options.attributeFilter?.length)delete options.attributes,delete options.attributeFilter;
      context.observer.observe(element,options);
    }
  }
  function record(root,appId,report,targets=[]){
    if(!root?.isConnected)return;
    let context=mounts.get(root);
    if(!context){context={root,appId,results:new Map(),history:[],pending:null,observer:null,bindings:[],markers:[]};mounts.set(root,context);}
    context.report=report;
    context.bindings=targets.filter(t=>t.kind==='region'&&t.element).map(t=>({id:t.id,element:t.element,
      attribute:t.element.getAttribute('data-mcel-region-id')===t.id?'data-mcel-region-id':'data-mcel-region'}));
    context.markers=[['theme','data-mcel-semantic-color-full'],['form','data-mcel-form-profile'],['chrome','data-mcel-semantic-chrome']]
      .filter(([law,attribute])=>report?.steps?.[law]==='applied'&&root.hasAttribute(attribute))
      .map(([law,attribute])=>({law,attribute,value:root.getAttribute(attribute)}));
    run(context,'mount');
    // The host's post-mount work runs before the deferred second check.
    schedule(context,'post-mount');
  }
  function postMount(root,appId,report){
    if(!mounts.has(root))record(root,appId,report);
    const context=mounts.get(root);
    if(context)schedule(context,'post-mount');
  }
  function refresh(root,law,result){
    const context=mounts.get(root);
    if(!context||!result)return;
    const step=result.status==='applied'?'applied':'refused';
    const reason=step==='applied'?undefined:safe(result.reason||result.status);
    if(context.report?.steps?.[law]===step&&context.report?.steps?.[law+'Reason']===reason)return;
    context.report={...context.report,steps:{...context.report?.steps,[law]:step,[law+'Reason']:reason}};
    schedule(context,'recomposition');
  }
  function updateMarker(root,law,attribute){
    const context=mounts.get(root);if(!context)return;
    const marker=context.markers.find(m=>m.law===law&&m.attribute===attribute);
    if(marker&&root.hasAttribute(attribute))marker.value=root.getAttribute(attribute);
  }
  function snapshot(root){
    const context=mounts.get(root);
    return context?{schema,appId:context.appId,checks:[...context.results.values()].map(v=>v.report),history:context.history.slice()}:null;
  }
  function release(root){
    const context=mounts.get(root);if(!context)return;
    context.observer?.disconnect();if(context.pending!==null)global.clearTimeout(context.pending);mounts.delete(root);
    try{global.MCELDiagnosticsCounterWidget?.releaseMountSelfTests?.(root);}catch(_){}
  }
  global.McelMountSelfTests=Object.freeze({record,postMount,refresh,snapshot,release,updateMarker});
})(window);
