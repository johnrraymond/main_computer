"use strict";
/* Presentation binding over existing semantic forms and capability ports.
   Hidden wire controls are submitted fields, not a separate save path. */
var McelWebStudioConfiguration=(()=>{
  const kinds={fastapi:'fastapi',express:'node-express',worker:'worker',greatLibrary:'great-library'};
  const labels={fastapi:'FastAPI',express:'Express',worker:'Worker',greatLibrary:'Great Library'};
  const caps=['api','forms','database','blog','auth','email','jobs','webhooks','ai','secrets','logs'];
  function mount({root,state,run,port,notice}){
    const form=id=>root.querySelector('form[data-intent="intent:'+id+'"]');
    const runtime=form('configure-runtimes'),advanced=form('configure-backend'),discover=form('discover-controller'),target=form('configure-target');
    if(!runtime||!advanced||!discover||!target)throw Error('Website configuration forms unavailable');
    const wire=f=>f.querySelector('[name="config"]');
    for(const f of [runtime,discover,target])wire(f).closest('label').hidden=true;
    const node=(tag,text,attrs={})=>{const el=document.createElement(tag);if(text)el.textContent=text;for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);return el;};
    function field(host,label,el){const wrap=node('label',label);wrap.append(el);host.append(wrap);return el;}
    function input(host,label,placeholder=''){return field(host,label,node('input','',{type:'text',placeholder,'aria-label':label}));}
    function select(host,label){return field(host,label,node('select','',{'aria-label':label}));}
    function choices(el,rows,value=''){el.replaceChildren(node('option','Select…',{value:''}));for(const r of rows)el.append(node('option',r.label,{value:r.value}));el.value=value;}
    function button(host,label,fn){const el=node('button',label,{type:'button'});el.addEventListener('click',fn);host.append(el);return el;}
    const editor=node('div','',{'data-ws-runtime-editor':''});runtime.insertBefore(editor,runtime.querySelector('button[type=submit]'));
    const rtStatus=node('p','Inspect the saved runtime declaration first.',{'data-ws-runtime-status':''});editor.append(rtStatus);
    const boxes=Object.fromEntries(Object.keys(kinds).map(k=>[k,runtime.querySelector('[name="'+k+'"]')]));
    const editors={};let runtimeKey='',targetKey='',saved=null,inventory=null,disposed=false,runtimeOrder=[],selectionVersion=0,discoveryVersion=-1;
    const context=()=>{const s=state('source');return s?.site&&s.site===state('site')?s.site+'@'+s.revision:'';};
    function rowEditor(k,row){
      const group=node('fieldset','',{'data-ws-runtime':k});group.append(node('legend',labels[k]+' declaration'));
      if(k==='greatLibrary'){
        group.append(node('p','Packaged publication, catalogue, assets, identity, commerce and entitlements. Requires PostgreSQL and persistent asset and monetary fence storage. Local or remote publication provisions this runtime when selected alone. Saving selects the runtime only; mixed and development provisioning remain blocked.'));
        const contract=port.configurationEvidence().packages?.['great-library'];
        group.append(node('p','External package: '+(state('runtime-report')?.packageLocation||'Not registered')));
        if(contract?.status==='described_not_provisioned'){
          group.append(node('p','Runtime '+contract.runtime_version+' · '+contract.routes.length+' HTTP operations · '+contract.api_namespace+' · '+contract.database_image+' · production commerce locked.'));
          const details=node('details');details.append(node('summary','API, configuration and transport contract'));
          details.append(node('pre',JSON.stringify({configuration:contract.configuration,persistent_volumes:contract.persistent_volumes,routes:contract.routes},null,2)));
          const schema=node('details');schema.append(node('summary','Full OpenAPI JSON'));const spec=node('textarea','',{'aria-label':'Great Library OpenAPI JSON','readonly':'readonly','rows':'12'});spec.value=JSON.stringify(contract.openapi,null,2);schema.append(spec);details.append(schema);group.append(details);
        }else group.append(node('p',contract?.reason||'Save the runtime selection and inspect to load its package contract.'));
        editor.append(group);return {group,value:()=>({runtime:kinds[k]})};
      }
      const entry=input(group,labels[k]+' entry',k==='fastapi'?'backend/python/app.py':k==='express'?'backend/node/app.js':'backend/worker/job.py');
      const base=input(group,labels[k]+' base path',k==='fastapi'?'/api/python':k==='express'?'/api/node':'/api');
      entry.value=row?.entry||'';base.value=row?.base_path||'';
      const capGroup=node('fieldset');capGroup.append(node('legend','Capabilities'));const capInputs={};
      for(const cap of caps){const el=node('input','',{type:'checkbox','aria-label':labels[k]+' capability '+cap});el.checked=row?.capabilities.includes(cap)||false;capInputs[cap]=el;field(capGroup,cap,el);}group.append(capGroup);
      const routes=node('div','',{'data-ws-routes':k});group.append(routes);
      const routeEditors=[];
      function addRoute(r={}){const line=node('fieldset','',{'data-ws-route':''});const method=select(line,'HTTP method');choices(method,['GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS'].map(v=>({value:v,label:v})),r.method||'GET');const path=input(line,'Route path'),name=input(line,'Route name'),source=input(line,'Route source');path.value=r.path||'';name.value=r.name||'';source.value=r.source||'';const e={line,method,path,name,source};routeEditors.push(e);button(line,'Remove route',()=>{routeEditors.splice(routeEditors.indexOf(e),1);line.remove();syncRuntime();});routes.append(line);}
      for(const r of row?.routes||[])addRoute(r);
      if(k!=='worker')button(group,'Add '+labels[k]+' route',()=>{addRoute();syncRuntime();});
      const value=()=>({runtime:kinds[k],base_path:base.value,entry:entry.value,capabilities:[...new Set([...(row?.capabilities||[]),...caps])].filter(c=>capInputs[c].checked),routes:routeEditors.map(({method,path,name,source})=>({method:method.value,path:path.value,name:name.value,source:source.value}))});
      group.addEventListener('input',syncRuntime);group.addEventListener('change',syncRuntime);editor.append(group);return {group,value};
    }
    function syncRuntime(){
      if(!runtimeKey||runtimeKey!==context())return;
      for(const k of Object.keys(kinds)){if(boxes[k].checked&&!editors[k])editors[k]=rowEditor(k);if(editors[k])editors[k].group.hidden=!boxes[k].checked;}
      const rows=[...new Set([...runtimeOrder,...Object.keys(kinds)])].filter(k=>boxes[k].checked).map(k=>editors[k].value());
      wire(runtime).value=JSON.stringify({runtimes:rows});
    }
    function hydrateRuntime(){
      const evidence=port.configurationEvidence().runtime,key=context();wire(advanced).readOnly=!!evidence;advanced.querySelector('button[type=submit]').hidden=!!evidence;if(!key||!evidence){runtimeKey='';for(const k of Object.keys(kinds)){boxes[k].checked=false;editors[k]?.group.remove();delete editors[k];}wire(runtime).value='';rtStatus.textContent='Inspect saved runtime or resolve incomplete legacy declaration in Advanced.';return;}
      runtimeKey=key;runtimeOrder=evidence.runtimes.map(r=>Object.keys(kinds).find(k=>kinds[k]===r.runtime));for(const k of Object.keys(kinds)){editors[k]?.group.remove();delete editors[k];const r=evidence.runtimes.find(r=>r.runtime===kinds[k]);boxes[k].checked=!!r;if(r)editors[k]=rowEditor(k,r);}
      rtStatus.textContent=evidence.format==='legacy'?'Legacy projection; saving explicitly converts the declaration.':'Saved selection. Uncheck to remove declaration and routes on the next publication; source files are retained.';syncRuntime();
    }
    function runtimeSubmit(e){syncRuntime();if(!runtimeKey||runtimeKey!==context()){e.preventDefault();e.stopImmediatePropagation();notice('Inspect the current saved runtime before saving.');}}
    runtime.addEventListener('submit',runtimeSubmit,true);for(const box of Object.values(boxes))box.addEventListener('change',syncRuntime);
    button(editor,'Discard runtime edits',hydrateRuntime);
    function guardAdvanced(e){if(port.configurationEvidence().runtime){e.preventDefault();e.stopImmediatePropagation();notice('Use the runtime configuration controls for complete declarations.');}}
    advanced.addEventListener('submit',guardAdvanced,true);
    const controllerHost=node('div','',{'data-ws-controller-selection':''});discover.insertBefore(controllerHost,discover.querySelector('button[type=submit]'));
    const controller=select(controllerHost,'Mother-registered Coolify controller');const cStatus=node('p','Inspect publishing targets to load registered controllers.',{'data-ws-controller-status':''});controllerHost.append(cStatus);
    const placement=node('div','',{'data-ws-placement':''});target.insertBefore(placement,target.querySelector('button[type=submit]'));
    const server=select(placement,'Destination server'),project=select(placement,'Coolify project'),environment=select(placement,'Coolify environment'),domain=input(placement,'Website domain','https://website.example.com'),cms=select(placement,'CMS target mode'),cmsUrl=input(placement,'External CMS URL','https://cms.example.com');
    choices(cms,[{value:'none',label:'No external CMS'},{value:'managed',label:'Managed CMS'},{value:'external',label:'External CMS'}],'none');
    const pStatus=node('p','Discover the selected controller to choose placement.',{'data-ws-placement-status':''});placement.append(pStatus);
    const keyOf=r=>JSON.stringify([r.network,r.controller_id]);
    const toOptions=rows=>(rows||[]).map(r=>({value:r.uuid,label:r.name+' · '+r.uuid}));
    const selector=()=>{try{const [network,controller_id]=JSON.parse(controller.value);return {network,controller_id};}catch(_){return null;}};
    function syncTarget(){const sel=selector();cmsUrl.disabled=placement.dataset.locked==='true'||cms.value!=='external';if(!sel||!inventory||!server.value||!project.value||!environment.value||!domain.value||!['none','managed','external'].includes(cms.value)||(cms.value==='external'&&!cmsUrl.value)){wire(target).value='';return;}
      const config={...sel,server_uuid:server.value,project_uuid:project.value,environment_uuid:environment.value,domain:domain.value,cms_url:cms.value==='external'?cmsUrl.value:''};if(cms.value==='managed')config.cms_mode='managed';wire(target).value=JSON.stringify(config);}
    function clearPlacement(){inventory=null;for(const el of [server,project,environment])choices(el,[]);syncTarget();}
    function updateEnvironments(value=''){choices(environment,toOptions(inventory?.environments_by_project?.[project.value]),value);syncTarget();}
    function controllerChanged(){++selectionVersion;clearPlacement();wire(discover).value=selector()?JSON.stringify(selector()):'';pStatus.textContent='Discover the selected controller to choose placement.';}
    controller.addEventListener('change',controllerChanged);project.addEventListener('change',()=>updateEnvironments());for(const el of [server,environment,domain,cms,cmsUrl]){el.addEventListener('input',syncTarget);el.addEventListener('change',syncTarget);}
    function hydratePublishing(){++selectionVersion;const e=port.configurationEvidence().publishing;targetKey=context();saved=e?.coolify_target||null;clearPlacement();const reg=e?.mother_controllers;const rows=reg?.status==='available'?reg.controllers:[];choices(controller,(rows||[]).map(r=>({value:keyOf(r),label:r.controller_id+' · '+r.network})),saved?keyOf(saved):'');wire(discover).value=selector()?JSON.stringify(selector()):'';
      domain.value=saved?.domain||'';cms.value=saved?.cms_mode==='managed'?'managed':saved?.cms_url?'external':'none';cmsUrl.value=saved?.cms_url||'';cStatus.textContent=!e?'Inspect publishing targets to load registered controllers.':reg?.status!=='available'?'Mother registry unavailable; refresh after recovery.':!rows.length?'No registered Coolify controllers. Register through the existing Mother workflow.':saved&&!controller.value?'Saved controller is not in the available registry.':'Choose a registered controller, then discover placement.';
      pStatus.textContent=e?.target_unresolved?'Unresolved deployment receipt: reconcile before changing target.':e?.target_locked?'Existing managed placement is immutable.':saved?'Saved placement: '+[saved.server_uuid,saved.project_uuid,saved.environment_uuid].join(' / ')+'; discover to load names.':'Discover the selected controller to choose placement.';
      const locked=!!(e?.target_locked||e?.target_unresolved);placement.dataset.locked=String(locked);controller.disabled=locked||!rows.length;for(const el of [server,project,environment,domain,cms])el.disabled=locked;cmsUrl.disabled=locked||cms.value!=='external';
      if(saved){for(const [el,k] of [[server,'server_uuid'],[project,'project_uuid'],[environment,'environment_uuid']])choices(el,[{value:saved[k],label:'Saved · '+saved[k]}],saved[k]);}syncTarget();}
    function hydrateInventory(){const v=port.configurationEvidence().placement;const sel=selector();if(!v||!sel||keyOf(v)!==keyOf(sel)||targetKey!==context()||discoveryVersion!==selectionVersion)return;inventory=v;const match=saved&&keyOf(saved)===keyOf(v);choices(server,toOptions(v.servers.filter(r=>r.is_usable!==false&&r.is_reachable!==false)),match?saved.server_uuid:'');choices(project,toOptions(v.projects),match?saved.project_uuid:'');updateEnvironments(match?saved.environment_uuid:'');if(placement.dataset.locked!=='true')pStatus.textContent='Observed placement inventory; saving validates DNS and placement. No deployment.';syncTarget();}
    function guardDiscovery(e){if(targetKey!==context()||!wire(discover).value){e.preventDefault();e.stopImmediatePropagation();notice('Select a registered Mother controller first.');}else{discoveryVersion=selectionVersion;clearPlacement();pStatus.textContent='Discovering placement…';}}
    function guardTarget(e){syncTarget();const ev=port.configurationEvidence().publishing;if(targetKey!==context()||!wire(target).value||ev?.target_locked||ev?.target_unresolved){e.preventDefault();e.stopImmediatePropagation();notice('Select and discover an eligible placement before saving; reconcile or review immutable targets separately.');}}
    discover.addEventListener('submit',guardDiscovery,true);target.addEventListener('submit',guardTarget,true);button(placement,'Discard placement edits',hydratePublishing);
    function reset(){hydrateRuntime();hydratePublishing();}
    function settled(e){if(disposed||e.detail?.phase!=='settled')return;const id=e.detail.intentId;if(e.detail.disposition!=='completed'){if(id==='intent:discover-controller')pStatus.textContent='Placement discovery refused or unavailable; select and discover again.';return;}
      if(id==='intent:inspect-runtime'){hydrateRuntime();return;}
      if(id==='intent:inspect-publishing'){hydratePublishing();return;}
      if(id==='intent:discover-controller'){hydrateInventory();return;}
      if(id==='intent:open-site'||(runtimeKey&&runtimeKey!==context())||(targetKey&&targetKey!==context())){reset();}
      if(['intent:configure-target','intent:publish-site','intent:reconcile-publishing'].includes(id)&&context())queueMicrotask(()=>{if(!disposed)void run('inspect-publishing');});
    }
    root.addEventListener('mcel:parity-operation',settled);root.addEventListener('mcel:collection-selection',reset);
    const onClick=e=>{const tab=e.target.closest('[role="tab"]');if(tab&&tab.textContent.includes('Deployment and publishing')&&context()&&!port.configurationEvidence().publishing)queueMicrotask(()=>{if(!disposed)void run('inspect-publishing');});};root.addEventListener('click',onClick);
    reset();return Object.freeze({dispose(){disposed=true;root.removeEventListener('mcel:parity-operation',settled);root.removeEventListener('mcel:collection-selection',reset);root.removeEventListener('click',onClick);}});
  }
  return Object.freeze({mount});
})();
