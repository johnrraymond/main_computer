"use strict";
/* Bounded visual editing engine, not a website preview or application shell.
 * Source is inert; no authored runtime, head, scripts, or network assets run.
 * Unsupported markup remains editable in the source surface, never silently dropped.
 */
(function(global){
 const CDN='https://cdnjs.cloudflare.com/ajax/libs/grapesjs/0.22.14/';
 const tags=new Set('a abbr address article aside b blockquote br caption cite code dd del details div dl dt em figcaption figure footer h1 h2 h3 h4 h5 h6 header hr i img kbd li main mark nav ol p pre q s samp section small span strong sub summary sup table tbody td th thead tfoot time tr u ul var'.split(' '));
 const attrs=new Set('id class title role lang dir style tabindex href target rel src alt width height colspan rowspan scope datetime open'.split(' '));
 const assert=(v,m)=>{if(!v)throw Error(m);};
 function safeCss(css){
   const text=css.replace(/\/\*[\s\S]*?\*\//g,'');
   assert(!/[<\\\x00]|@\s*(?:import|font-face|namespace)|(?:url|image-set|expression|src)\s*\(|(?:behavior|-moz-binding)\s*:/i.test(text),'Visual mode does not admit network-backed or executable CSS. Use source editing.');
   return css;
 }
 function safeBody(html){
   const template=document.createElement('template');template.innerHTML=html;
   for(const el of template.content.querySelectorAll('*')){
     assert(el.namespaceURI==='http://www.w3.org/1999/xhtml'&&tags.has(el.localName),'Visual mode does not admit <'+el.localName+'>. Use source editing.');
     for(const {name,value} of [...el.attributes]){
       assert(attrs.has(name)||/^aria-[a-z0-9-]+$/.test(name)||(/^data-[a-z0-9_-]+$/.test(name)&&!name.startsWith('data-gjs')),'Visual mode does not admit attribute '+name+'. Use source editing.');
       if(name==='style')safeCss(value);
       if(name==='href')assert(el.localName==='a'&&/^(?:#|\/(?!\/)|https?:\/\/)[^\x00-\x20\\]*$/i.test(value),'Visual mode does not admit this link. Use source editing.');
       if(name==='src')assert(el.localName==='img'&&/^data:image\/(?:png|jpeg|gif|webp);base64,[a-z0-9+/=]+$/i.test(value),'Visual mode admits embedded raster images only. Use source editing for other assets.');
     }
   }
   return template.innerHTML;
 }
 function splitDocument(html){
   // Match the explicit body boundary, retaining head and trailing bytes.
   // Incumbent generated sites sometimes contain a duplicate nested body.
   const opening=/<body(?:\s[^<>]*?)?>/i.exec(html);
   if(!opening){assert(!/<(?:!doctype|html|head|body)\b/i.test(html),'Cannot establish the document body boundary. Use source editing.');return {body:safeBody(html),assemble:b=>b};}
   const ends=[...html.matchAll(/<\/body\s*>/gi)],end=ends.at(-1);
   assert(end&&end.index>=opening.index+opening[0].length,'Cannot establish the document body boundary. Use source editing.');
   let start=opening.index+opening[0].length,stop=end.index;
   let body=html.slice(start,stop);
   const nested=/^(\s*<body\s*>)/i.exec(body),nestedEnd=/(<\/body\s*>\s*)$/i.exec(body);
   if(nested&&nestedEnd){start+=nested[0].length;stop-=nestedEnd[0].length;body=html.slice(start,stop);}
   assert(!/<\/?(?:body|html|head)\b/i.test(body),'Ambiguous document body. Use source editing.');
   return {body:safeBody(body),assemble:b=>html.slice(0,start)+b+html.slice(stop)};
 }
 function loadAsset(tag,url,signal,owner){
   return new Promise((resolve,reject)=>{
     const el=document.createElement(tag);owner.push(el);
     if(tag==='link'){el.rel='stylesheet';el.href=url;}else{el.src=url;el.async=true;}
     el.crossOrigin='anonymous';
     let done=false;
     const finish=err=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener('abort',abort);el.onload=el.onerror=null;if(err){el.remove();reject(err);}else resolve();};
     const abort=()=>finish(Error('Visual engine load cancelled'));
     const timer=setTimeout(()=>finish(Error('GrapesJS asset load timed out')),15000);
     el.onload=()=>finish();el.onerror=()=>finish(Error('GrapesJS asset unavailable: '+url));
     if(signal.aborted){abort();return;}signal.addEventListener('abort',abort,{once:true});document.head.append(el);
   });
 }
 async function load(signal,assets){
   await loadAsset('link',CDN+'css/grapes.min.css',signal,assets);
   if(!global.grapesjs||global.grapesjs.version!=='0.22.14')await loadAsset('script',CDN+'grapes.min.js',signal,assets);
   assert(global.grapesjs?.version==='0.22.14'&&typeof global.grapesjs.init==='function','Expected GrapesJS 0.22.14 unavailable');
   return global.grapesjs;
 }
 // Specialized engine UI only. The surrounding project actions, status and
 // persistence are authored in MCEL. No storage manager, uploads or publish.
 function waitReady(editor,signal){
   return new Promise((resolve,reject)=>{
     let done=false;
     const finish=err=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener('abort',abort);if(err)reject(err);else resolve();};
     const abort=()=>finish(Error('Visual editor initialization cancelled'));
     const timer=setTimeout(()=>finish(Error('GrapesJS editor initialization timed out')),15000);
     if(signal.aborted){abort();return;}
     signal.addEventListener('abort',abort,{once:true});
     try{editor.onReady(()=>finish());}catch(error){finish(error);}
   });
 }
 function create({host,notice=()=>{},onChange=()=>{},loader=load}={}){
   let current=null,pending=null,closed=false;
   const clear=()=>{
     const session=current||pending;if(!session)return;
     current=null;pending=null;session.abort.abort();
     try{session.editor?.destroy();}finally{session.assets.forEach(el=>el.remove());session.container.remove();}
   };
   async function open({site,html,css}){
     assert(!closed&&!current&&!pending,'Visual design already open');
     const doc=splitDocument(html);safeCss(css);
     const mount=host();assert(mount?.isConnected,'Canonical visual host unavailable');
     const container=document.createElement('div');container.dataset.webStudioCanvas='';container.setAttribute('aria-label','GrapesJS website design canvas');
     container.style.minHeight='480px';container.style.width='100%';container.inert=true;mount.append(container);
     const session={site,html,css,doc,container,assets:[],abort:new AbortController(),editor:null,ready:false};pending=session;
     try{
       const engine=await loader(session.abort.signal,session.assets);
       assert(!closed&&pending===session&&!session.abort.signal.aborted,'Visual load superseded');
       const editor=engine.init({container,height:'540px',width:'auto',fromElement:false,storageManager:false,noticeOnUnload:false,
         allowScripts:0,telemetry:false,keepUnusedStyles:true,avoidInlineStyle:false,
         parser:{optionsHtml:{allowScripts:false,allowUnsafeAttr:false,allowUnsafeAttrValue:false}},
         assetManager:{upload:false,assets:[]},canvas:{scripts:[],styles:[]},
         deviceManager:{devices:[{name:'Desktop',width:''},{name:'Tablet',width:'768px',widthMedia:'992px'},{name:'Mobile',width:'375px',widthMedia:'640px'}]}});
       session.editor=editor;
       // Do not let authoring links/forms navigate or invoke site code.
       const restrictFrame=()=>{
         const d=editor.Canvas?.getDocument?.();if(!d?.head||session.documents?.has(d))return;
         (session.documents??=new Set()).add(d);
         const policy=d.createElement('meta');policy.httpEquiv='Content-Security-Policy';policy.dataset.webStudioDesignPolicy='';
         policy.content="default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; object-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'";
         d.head.prepend(policy);
         d.addEventListener('click',e=>{if(e.target?.closest?.('a'))e.preventDefault();},true);
         d.addEventListener('submit',e=>e.preventDefault(),true);
       };
       editor.on('canvas:frame:load:head',restrictFrame);
       editor.on('canvas:frame:load:body',restrictFrame);
       await waitReady(editor,session.abort.signal);
       assert(!closed&&pending===session&&!session.abort.signal.aborted,'Visual initialization superseded');
       restrictFrame();
       // The engine must expose a live frame and the static-content policy
       // before it receives authored source; no fake or empty canvas success.
       assert(editor.Canvas?.getDocument?.()?.head?.querySelector('[data-web-studio-design-policy]'),'Visual canvas document or restrictive policy unavailable');
       for(const id of ['preview','fullscreen','export-template','gjs-open-import-template'])editor.Panels?.removeButton?.('options',id);
       editor.setComponents(doc.body);editor.setStyle(css);
       const blocks={ 'ws-section':['Section','<section><h2>Section title</h2><p>Section content</p></section>'], 'ws-text':['Text','<p>Write your text</p>'], 'ws-heading':['Heading','<h2>Heading</h2>'], 'ws-features':['Features','<section class="mc-feature-grid"><article class="mc-feature"><h3>Feature</h3><p>Description</p></article></section>'], 'ws-cta':['Call to action','<section class="mc-cta"><h2>Take the next step</h2><a href="#contact">Contact</a></section>'], 'ws-blog':['Blog list','<section class="mc-blog-widget" data-mc-widget="blog-list" data-source-ref="blog.posts" data-limit="3"><div data-mc-blog-posts="">Blog posts</div></section>'], 'ws-blog-post':['Blog post viewer','<section data-mc-widget="blog-post-viewer" data-source-ref="blog.posts" data-route-prefix="/blog/"><div data-mc-blog-post-viewer="">Blog post</div></section>'], 'ws-footer':['Footer','<footer><p>Footer content</p></footer>'] };
       for(const [id,[label,content]] of Object.entries(blocks))editor.BlockManager.add(id,{label,category:'Website',content});
       session.initialHtml=editor.getHtml();session.initialCss=editor.getCss()||'';
       assert(typeof session.initialHtml==='string','Visual engine serialization unavailable');
       restrictFrame();
       editor.on('update',()=>{session.updates=(session.updates||0)+1;if(current===session&&session.ready)onChange();});
       session.ready=true;current=session;pending=null;container.inert=false;
       notice('Visual design · '+site+' · stage changes to review source before saving');
       return true;
     }catch(error){if(current===session||pending===session)clear();throw error;}
   }
   function fingerprint(){try{return current?JSON.stringify([current.editor.getHtml(),current.editor.getCss()||'']):null;}catch(_){return 'unreadable:'+String(current?.updates||0);}}
   function changed(){return !!current&&(current.editor.getHtml()!==current.initialHtml||(current.editor.getCss()||'')!==current.initialCss);}
   function serialize(site){
     assert(current?.site===site,'Visual design site changed');
     const s=current,html=s.editor.getHtml(),css=s.editor.getCss()||'';
     // Preserve original bytes unless this representation actually changed.
     return {html:html===s.initialHtml?s.html:s.doc.assemble(safeBody(html)),css:css===s.initialCss?s.css:safeCss(css)};
   }
   return Object.freeze({open,changed,fingerprint,serialize,active:()=>!!current,close:clear,dispose:()=>{closed=true;clear();}});
 }
 global.McelWebStudioDesign=Object.freeze({create,splitDocument,safeCss});
})(globalThis);
