"use strict";
/* Bounded visual editing engine, not a website preview or application shell.
 * Source is inert; no authored runtime, head, scripts, or network assets run.
 * Unsupported markup remains editable in the source surface, never silently dropped.
 */
(function(global){
 const CDN='https://cdnjs.cloudflare.com/ajax/libs/grapesjs/0.22.14/';
 const ICON_CSS='https://cdnjs.cloudflare.com/ajax/libs/font-awesome/4.7.0/css/font-awesome.min.css';
 const tags=new Set('a abbr address article aside b blockquote br caption cite code dd del details div dl dt em figcaption figure footer h1 h2 h3 h4 h5 h6 header hr i img kbd li main mark nav ol p pre q s samp section small span strong sub summary sup table tbody td th thead tfoot time tr u ul var'.split(' '));
 const attrs=new Set('id class title role lang dir style tabindex href target rel src alt width height colspan rowspan scope datetime open'.split(' '));
 const assert=(v,m)=>{if(!v)throw Error(m);};
 function safeCss(css){
   const text=css.replace(/\/\*[\s\S]*?\*\//g,'');
   assert(!/[<\\\x00]|@\s*(?:import|font-face|namespace)|(?:url|image-set|expression|src)\s*\(|(?:behavior|-moz-binding)\s*:/i.test(text),'Visual mode does not admit network-backed or executable CSS. Use source editing.');
   return css;
 }
 function safeBody(html, mapping=null, reverse=false){
   const template=document.createElement('template');template.innerHTML=html;
   for(const el of template.content.querySelectorAll('*')){
     assert(el.namespaceURI==='http://www.w3.org/1999/xhtml'&&tags.has(el.localName),'Visual mode does not admit <'+el.localName+'>. Use source editing.');
     for(const {name,value} of [...el.attributes]){
       assert(attrs.has(name)||/^aria-[a-z0-9-]+$/.test(name)||(/^data-[a-z0-9_-]+$/.test(name)&&!name.startsWith('data-gjs')),'Visual mode does not admit attribute '+name+'. Use source editing.');
       if(name==='style')safeCss(value);
       if(name==='href')assert(el.localName==='a'&&/^(?:#|\/(?!\/)|https?:\/\/)[^\x00-\x20\\]*$/i.test(value),'Visual mode does not admit this link. Use source editing.');
       if(name==='src'){
         assert(el.localName==='img','Visual mode admits raster images only');
         const mapped=reverse?mapping?.reverse.get(value):mapping?.forward.get(value);
         if(mapped!==undefined)el.setAttribute('src',mapped);
         else assert(/^data:image\/(?:png|jpeg|gif|webp);base64,[a-z0-9+/=]+$/i.test(value),'Visual mode admits embedded raster or observed public project images only. Use source editing for other assets.');
       }
     }
   }
   return template.innerHTML;
 }
 function splitDocument(html,mapping=null){
   // Match the explicit body boundary, retaining head and trailing bytes.
   // Incumbent generated sites sometimes contain a duplicate nested body.
   const opening=/<body(?:\s[^<>]*?)?>/i.exec(html);
   if(!opening){assert(!/<(?:!doctype|html|head|body)\b/i.test(html),'Cannot establish the document body boundary. Use source editing.');return {body:safeBody(html,mapping),assemble:b=>b};}
   const ends=[...html.matchAll(/<\/body\s*>/gi)],end=ends.at(-1);
   assert(end&&end.index>=opening.index+opening[0].length,'Cannot establish the document body boundary. Use source editing.');
   let start=opening.index+opening[0].length,stop=end.index;
   let body=html.slice(start,stop);
   const nested=/^(\s*<body\s*>)/i.exec(body),nestedEnd=/(<\/body\s*>\s*)$/i.exec(body);
   if(nested&&nestedEnd){start+=nested[0].length;stop-=nestedEnd[0].length;body=html.slice(start,stop);}
   assert(!/<\/?(?:body|html|head)\b/i.test(body),'Ambiguous document body. Use source editing.');
   return {body:safeBody(body,mapping),assemble:b=>html.slice(0,start)+b+html.slice(stop)};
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
   // GrapesJS 0.22.14 normally inserts cssIcons itself into the host head.
   // Own that pinned editor-chrome stylesheet so close/cancel/dispose removes it.
   await loadAsset('link',ICON_CSS,signal,assets);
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
 // Keep block styles on the inserted components, not in the project's global
 // stylesheet or application chrome. Existing site classes remain available to
 // the author. Responsive grids collapse without a separate media stylesheet.
 // The two image placeholders are inert embedded raster assets; actual project
 // assets and import remain under WS09C2, never GrapesJS storage/upload.
 const heroImage='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAGAAAAA8CAIAAAAWtijjAAACDElEQVR42u3bsVHDMBQG4FhHm8ulcRYIRbIEC3iEdJ6EnhXoMgILeIo0TAAFRRpKiuSCiWUkvff+J9n3VHIk+vPpl634oFpt9gsb48MZgQEZkAEZkAFNdjxMOv3X++vwh+ttKzhFNdFzkJcGweRmqRP5OzNsEOFjM6tkF+kZAdF2DXOvuXnr8F9rW2wWQPxbEvkdrEEGZEAGZEAGZEDYwf9qTn4HSaC66axBAR2cEadEnNfKPO4Yuny8PRVypM78uKNuOm9ritpunDCsBsVMjKhSZI8u3emHJIShA8UvSxaj9bb1JkwNQwRKLa3mJWlYHE4eChB5S4OYyAlj8qQB8S+9aCPxaicACd6YQEyIascCid+2xY1A7Y4CAh1qpIyg1Q4DoY98TCZEvH6kAJDOgZhmpLNyo0D63xWSmNRWzklNf9gt1S4laotXN52nQanT39EcT2dcj/R77WR1+FUaezzA0eFE+tOgpATBWWWrRNPht/sKxC8OwujCJFuc1EjVarOXLQ6CSXxPxUeqHttPhZ2sZpQUMiZVLBD/Lo5moiUMRgoDidCgjZgh/0kVAJLVQTAJJvSmGgUC0QgaIRIOU3mA0DR8Js3Fcxl1aNMpJDzslrdZfhukTEOokn7C4+l8BcqrEzTKGK96fvlelDTumLKvXHF/H9QXKaHXJf6/WAku5TaotGFABmRA0PEDMkXukd+yD5kAAAAASUVORK5CYII=';
 const splitImage='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAGAAAAA8CAIAAAAWtijjAAABLElEQVR42u2bIQvCQBiGb7JgM5qGsKh/YEmT1aZtwbBos1gMFovNuGCwabOaNO0PWAXxTxgNgkEY7MYd87s9bxrsOHYP7/t9G3zzWu2uQvlqgABAAAIQgAAkVr7W6qg/cOPY2fVScKVX8D3IGTS6mIiYCUBO2qfguXzdTdPtWjqXZLagi9HmASTyPehHk1tTyjkPvRcOImIAAhCA6GJGWgMOAhCAkIEatNqkxh9oOU8+F6dzZnDb0TDCQUQMQK7VIKsqXTVwEA6ii1GkAUQNoovhIABVHrHvhyUOImIIQAACkIgupjV9hIMApJTSGZqVJaZcDcjT+l/M0rhr0Anzbj0f96q8U6ZIW8paEId/m24iBiAAAUhOFyuncTy1t/lxv8NBRKzmEcNBAKqx3rp1MVFwbU8uAAAAAElFTkSuQmCC';
 function websiteBlocks(){
   const section='padding:clamp(1.5rem,5vw,4rem);box-sizing:border-box;';
   const grid='display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr));gap:1.5rem;align-items:center;';
   const image='display:block;width:100%;height:auto;border-radius:1rem;';
   const button='display:inline-block;padding:.8rem 1.1rem;border-radius:999px;background:#f59e0b;color:#111827;text-decoration:none;font-weight:700;';
   const secondary='display:inline-block;padding:.8rem 1.1rem;border:1px solid currentColor;border-radius:999px;color:inherit;text-decoration:none;';
   const actions='display:flex;flex-wrap:wrap;gap:.8rem;margin-top:1.5rem;';
   const eyebrow='margin:0 0 .7rem;font-size:.8rem;letter-spacing:.12em;text-transform:uppercase;font-weight:700;';
   const heading='margin:0;font-size:clamp(1.8rem,5vw,3.8rem);line-height:1.1;';
   const card='padding:1.5rem;border:1px solid #cbd5e1;border-radius:1rem;background:#fff;color:#0f172a;';
   // Anchor targets are editable examples, not fixed IDs that collide when
   // an author inserts the same block twice. Blog selectors are runtime law.
   return {
     'ws-section':['Section','<section><h2>Section title</h2><p>Section content</p></section>'],
     'ws-text':['Text','<p>Write your text</p>'],
     'ws-heading':['Heading','<h2>Heading</h2>'],
     'ws-hero':['Hero',`<section class="mc-section mc-hero" style="${section}${grid}background:linear-gradient(135deg,#020617,#1e1b4b);color:#f8fafc;"><div><p class="mc-eyebrow" style="${eyebrow}color:#93c5fd;">Main Computer Websites</p><h1 style="${heading}">Build a real website visually.</h1><p class="mc-lede" style="line-height:1.65;color:#cbd5e1;">Edit sections, save files and publish your website.</p><div class="mc-actions" style="${actions}"><a class="mc-button" style="${button}" href="#contact">Start building</a><a class="mc-button secondary" style="${secondary}" href="#features">See features</a></div></div><figure class="mc-image-card" style="margin:0;"><img style="${image}" src="${heroImage}" alt="Abstract website preview"></figure></section>`],
     'ws-features':['Features',`<section class="mc-section mc-feature-grid" style="${section}${grid}align-items:stretch;background:#f8fafc;">${[['Visual editing','Edit content using the visual canvas.'],['Baked files','Save normal HTML, CSS and JavaScript files.'],['Project URLs','Each website has its own project and publishing targets.']].map(([title,body])=>`<article class="mc-feature" style="${card}"><strong>${title}</strong><p>${body}</p></article>`).join('')}</section>`],
     'ws-split':['Image split',`<section class="mc-section mc-split" style="${section}${grid}background:#fff;color:#0f172a;"><img style="${image}" src="${splitImage}" alt="Website workstation illustration"><div><p class="mc-eyebrow" style="${eyebrow}">Real assets</p><h2 class="mc-heading" style="${heading}">Start with usable sections.</h2><p class="mc-lede" style="color:#334155;line-height:1.65;">Edit the copy, replace the image and save normal website files.</p></div></section>`],
     'ws-cta':['Call to action',`<section class="mc-section mc-cta" style="${section}text-align:center;background:#0f172a;color:#f8fafc;"><p class="mc-eyebrow" style="${eyebrow}color:#93c5fd;">Ready to publish</p><h2 class="mc-heading" style="${heading}">Take the next step.</h2><p class="mc-lede" style="color:#cbd5e1;">Publish when the draft looks right.</p><div class="mc-actions" style="${actions}justify-content:center;"><a class="mc-button" style="${button}" href="#contact">Contact</a></div></section>`],
     'ws-blog':['Blog list',`<section class="mc-section mc-blog-widget" style="${section}" data-mc-widget="blog-list" data-source-ref="blog.posts" data-limit="3"><div class="mc-blog-widget__header" style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:1rem;"><div><p class="mc-eyebrow" style="${eyebrow}">Latest posts</p><h2 class="mc-heading" style="${heading}">From the blog</h2></div><a class="mc-button secondary" style="${secondary}" href="/blog">View all</a></div><div class="mc-blog-widget__items" data-mc-blog-posts><article class="mc-blog-widget__placeholder">Blog posts will appear here when Blog is configured.</article></div></section>`],
     'ws-blog-post':['Blog post viewer',`<section class="mc-section mc-blog-post-widget" style="${section}" data-mc-widget="blog-post-viewer" data-source-ref="blog.posts" data-route-prefix="/blog/"><a class="mc-blog-post-widget__back" href="/blog">← All posts</a><div data-mc-blog-post-viewer><article class="mc-blog-post-widget__empty">Open this page at /blog/&lt;slug&gt; to show a published post.</article></div></section>`],
     'ws-footer':['Footer',`<footer class="mc-section mc-footer" style="${section}display:flex;flex-wrap:wrap;justify-content:space-between;gap:1rem;background:#020617;color:#cbd5e1;"><strong>Main Computer Website</strong><span>Edit this footer in the visual editor.</span></footer>`]
   };
 }
 const MAX_IMAGE=4*1024*1024,MAX_TOTAL=12*1024*1024,MAX_COUNT=128;
 const assetPath=/^assets\/(?:[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}\/)*[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}\.(?:png|jpe?g|gif|webp)$/i;
 function makeMapping(rows){
   const map={forward:new Map(),reverse:new Map(),rows:new Map()};
   for(const row of rows)addMapping(map,row);
   return map;
 }
 function addMapping(map,row){
   assert(assetPath.test(row.path)&&/^image\/(png|jpeg|gif|webp)$/.test(row.mime)&&typeof row.data==='string'&&/^[A-Za-z0-9+/=]+$/.test(row.data)&&row.data.length<=4*Math.ceil(MAX_IMAGE/3),'Invalid observed image representation');
   map.rows.set(row.path,row);
   for(const ref of [row.path,'./'+row.path,'/'+row.path]){
     // The fragment distinguishes equal image bytes at distinct project paths.
     // It is never persisted: only exact, session-owned aliases are reversible.
     const src='data:'+row.mime+';base64,'+row.data+'#wsasset='+encodeURIComponent(ref);
     map.forward.set(ref,src);map.reverse.set(src,ref);
   }
 }
 function byteLength(encoded){return encoded.length*3/4-(encoded.endsWith('==')?2:encoded.endsWith('=')?1:0);}
 async function normalizeImage(file){
   assert(file&&file.size>0&&file.size<=MAX_IMAGE,'Choose a raster image no larger than 4 MiB');
   const raw=new Uint8Array(await file.arrayBuffer()),head=Array.from(raw.slice(0,12));
   const mime=head[0]===137&&head[1]===80&&head[2]===78&&head[3]===71?'image/png':head[0]===255&&head[1]===216&&head[2]===255?'image/jpeg':String.fromCharCode(...head.slice(0,6)).match(/^GIF8[79]a$/)?'image/gif':String.fromCharCode(...head.slice(0,4))==='RIFF'&&String.fromCharCode(...head.slice(8,12))==='WEBP'?'image/webp':'';
   assert(mime,'Only PNG, JPEG, GIF and WebP raster images are admitted');
   const bitmap=await createImageBitmap(new Blob([raw],{type:mime}));
   try{
     assert(bitmap.width>0&&bitmap.height>0&&bitmap.width*bitmap.height<=8000000,'Image exceeds 8 million pixels');
     const canvas=document.createElement('canvas');canvas.width=bitmap.width;canvas.height=bitmap.height;
     canvas.getContext('2d').drawImage(bitmap,0,0);
     const png=await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(Error('Image encoding failed')),'image/png'));
     assert(png.size<=MAX_IMAGE,'Normalized PNG exceeds 4 MiB');
     assert(global.crypto?.subtle,'Image import requires a secure browser context');
     const hash=Array.from(new Uint8Array(await global.crypto.subtle.digest('SHA-256',await png.arrayBuffer())),b=>b.toString(16).padStart(2,'0')).join('');
     const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('Image read failed'));reader.readAsDataURL(png);});
     return {path:'assets/ws-'+hash+'.png',mime:'image/png',data};
   }finally{bitmap.close();}
 }
 function create({host,notice=()=>{},onChange=()=>{},loader=load}={}){
   let current=null,pending=null,closed=false;
   const clear=()=>{
     const session=current||pending;if(!session)return;
     current=null;pending=null;session.abort.abort();
     try{session.editor?.destroy();}finally{session.assets.forEach(el=>el.remove());session.container.remove();}
   };
   async function open({site,html,css,images=[],stagedAssets={}}){
     assert(!closed&&!current&&!pending,'Visual design already open');
     const mapping=makeMapping([...images,...Object.entries(stagedAssets).map(([path,data])=>({path,data,mime:"image/png"}))]);
     const doc=splitDocument(html,mapping);safeCss(css);
     const mount=host();assert(mount?.isConnected,'Canonical visual host unavailable');
     const container=document.createElement('div');container.dataset.webStudioCanvas='';container.setAttribute('aria-label','GrapesJS website design canvas');
     container.style.minHeight='480px';container.style.width='100%';container.inert=true;mount.append(container);
     const session={site,html,css,doc,container,mapping,imports:{},importing:false,assets:[],abort:new AbortController(),editor:null,ready:false};pending=session;
     try{
       const engine=await loader(session.abort.signal,session.assets);
       assert(!closed&&pending===session&&!session.abort.signal.aborted,'Visual load superseded');
       const editor=engine.init({container,height:'540px',width:'auto',fromElement:false,storageManager:false,noticeOnUnload:false,
         allowScripts:0,telemetry:false,cssIcons:'',keepUnusedStyles:true,avoidInlineStyle:false,
         parser:{optionsHtml:{allowScripts:false,allowUnsafeAttr:false,allowUnsafeAttrValue:false}},
         assetManager:{upload:false,embedAsBase64:false,showUrlInput:false,dropzone:false,beforeUpload:()=>false,handleAdd:()=>notice('Use Import project image; external URLs are not admitted'),assets:[...mapping.rows.values()].map(r=>({src:mapping.forward.get(r.path),name:r.path}))},canvas:{scripts:[],styles:[]},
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
       for(const [id,[label,content]] of Object.entries(websiteBlocks()))editor.BlockManager.add(id,{label,category:'Website',content:safeBody(content)});
       session.initialHtml=editor.getHtml();session.initialCss=editor.getCss()||'';
       assert(typeof session.initialHtml==='string','Visual engine serialization unavailable');
       restrictFrame();
       editor.on('update',()=>{session.updates=(session.updates||0)+1;if(current===session&&session.ready)onChange();});
       session.ready=true;current=session;pending=null;container.inert=false;
       // These are controls of the specialized image/visual editor, not a
       // second application surface or a separate upload/persistence authority.
       const assetPolicy=document.createElement('style');assetPolicy.dataset.webStudioAssetPolicy='';
       assetPolicy.textContent='.gjs-am-asset .gjs-am-close, .gjs-am-file-uploader {display:none!important}';
       session.assets.push(assetPolicy);document.head.append(assetPolicy);
       const controls=document.createElement('div');controls.dataset.webStudioAssetControls='';
       const label=document.createElement('label');label.textContent='Import project image (normalized PNG) ';
       const input=document.createElement('input');input.type='file';input.accept='image/png,image/jpeg,image/gif,image/webp';input.setAttribute('aria-label','Import project image');label.append(input);controls.append(label);
       const pick=document.createElement('button');pick.type='button';pick.textContent='Insert or replace project image';controls.append(pick);container.prepend(controls);
       input.addEventListener('change',async()=>{
         if(!input.files?.length||session.importing)return;
         session.importing=true;input.disabled=true;onChange();
         try{
           const row=await normalizeImage(input.files[0]);
           assert(current===session&&!session.abort.signal.aborted,'Image import superseded');
           const old=mapping.rows.get(row.path);
           if(old){assert(old.data===row.data,'Image identity collision');notice('Image already in project library');return;}
           assert(mapping.rows.size<MAX_COUNT&&[...mapping.rows.values()].reduce((n,r)=>n+byteLength(r.data),byteLength(row.data))<=MAX_TOTAL,'Project image budget exceeded');
           addMapping(mapping,row);session.imports[row.path]=row.data;
           editor.AssetManager.add({src:mapping.forward.get(row.path),name:row.path});
           onChange();notice('Image staged in project library · select it in Asset Manager, then stage and save');
         }catch(e){if(current===session)notice(String(e.message||e));}
         finally{session.importing=false;input.disabled=false;input.value='';}
       });
       pick.addEventListener('click',()=>{
         try{
           assert(current===session&&!session.importing,'Finish importing the image first');
           editor.AssetManager.open({types:['image'],select:(asset,complete)=>{
             if(current!==session||!complete)return;
             const src=asset.getSrc();assert(mapping.reverse.has(src),'Only project images can be inserted from this picker');
             const selected=editor.getSelected?.();
             if(selected?.get?.('tagName')==='img'){selected.addAttributes({src});selected.set('src',src);}
             else editor.addComponents({type:'image',src,attributes:{src,alt:'Project image'}});
             if(complete)editor.AssetManager.close();
           }});
         }catch(e){notice(String(e.message||e));}
       });
       notice('Visual design · '+site+' · stage changes to review source before saving');
       return true;
     }catch(error){if(current===session||pending===session)clear();throw error;}
   }
   function fingerprint(){try{return current?JSON.stringify([current.editor.getHtml(),current.editor.getCss()||'',Object.keys(current.imports),current.importing]):null;}catch(_){return 'unreadable:'+String(current?.updates||0);}}
   function changed(){return !!current&&(current.importing||Object.keys(current.imports).length>0||current.editor.getHtml()!==current.initialHtml||(current.editor.getCss()||'')!==current.initialCss);}
   function serialize(site){
     assert(current?.site===site,'Visual design site changed');
     const s=current;assert(!s.importing,'Finish importing the image before staging or previewing');const html=s.editor.getHtml(),css=s.editor.getCss()||'';
     // Preserve original bytes unless this representation actually changed.
     return {html:html===s.initialHtml?s.html:s.doc.assemble(safeBody(html,s.mapping,true)),css:css===s.initialCss?s.css:safeCss(css)};
   }
   return Object.freeze({open,changed,fingerprint,serialize,pendingAssets:()=>{assert(!current?.importing,'Finish importing the image first');return {...current?.imports};},active:()=>!!current,close:clear,dispose:()=>{closed=true;clear();}});
 }
 global.McelWebStudioDesign=Object.freeze({create,splitDocument,safeCss});
})(globalThis);
