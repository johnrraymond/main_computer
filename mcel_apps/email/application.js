"use strict";
const mcel=require('@mcel/app');
module.exports=mcel.defineApp({id:'email',title:'Email',semanticVersion:'2'},dsl=>{
 const t=dsl.field.text(), num=dsl.field.integer();
 const navRows=dsl.field.list(dsl.field.record({id:t,label:t}),{key:'id'});
 const mailRows=dsl.field.list(dsl.field.record({id:t,sender:t,subject:t,preview:t,date:t,account:t}),{key:'id'});
 const detailShape=dsl.field.record({subject:t,from:t,to:t,date:t,body:t});
 const filesShape=dsl.field.list(dsl.field.record({id:t,name:t}),{key:'id'});
 const nav=dsl.state.derived('mail-navigation',navRows,{initial:[{id:'servers',label:'My Mail Servers'}]});
 const folderNav=dsl.state.derived('mail-folders',navRows);
 const account=dsl.state.rendererLocal('selected-account',t,{initial:''});
 const folder=dsl.state.rendererLocal('selected-folder',t,{initial:''});
 const viewShape=t.oneOf(['connecting','add','mail','reader','compose','servers']);
 // The workspace is a local choice, not a time-limited external observation.
 const view=dsl.state.rendererLocal('mail-view',viewShape,{initial:'connecting'});
 const transition=dsl.state.derived('mail-view-transition',viewShape);
 const messages=dsl.state.derived('messages',mailRows);
 const selected=dsl.state.rendererLocal('message',t,{initial:''});
 const folderContextShape=t.oneOf(['none','concrete','trash']);
 const folderContext=dsl.state.derived('folder-context',folderContextShape,{initial:'none'});
 const detail=dsl.state.derived('message-detail',detailShape);
 const files=dsl.state.derived('attachments',filesShape);
 const file=dsl.state.rendererLocal('attachment',t,{initial:''});
 const status=dsl.state.derived('mail-status',t,{initial:''});
 const page=dsl.state.derived('mail-page',t);
 const help=dsl.state.derived('enrollment-help',t,{initial:'Create a Main Computer-managed agent mailbox. Provider limits and terms apply; this is not a personal provider-owned account. Atomic Mail accepts an optional username (5–21 lowercase letters or digits, starting with a letter).'});
 const advancedHelp=dsl.state.derived('advanced-help',t,{initial:'Connect an existing account. Gmail and Yahoo use app passwords. Standard mail servers use encrypted IMAP and SMTP (TLS or STARTTLS). Outlook and Microsoft OAuth are not yet supported.'});
 const outlookHelp=dsl.state.derived('outlook-help',t,{initial:'Outlook requires Microsoft OAuth. This connector is not yet implemented. Use a supported existing account or a standard IMAP/SMTP server.'});
 const reader=dsl.capability.external('mail-reader',{risk:'external-read',description:'Authenticated Main Computer mail API; no provider credentials or native owner session exposed'});
 const writer=dsl.capability.external('mail-writer',{risk:'consequential',description:'Explicit user-requested encrypted enrollment, message flags and sending'});
 const intents=[];
 function op(cap,name,inputs,result,state,args={},extra={}){
  cap.operation(name,name.replace(/-([a-z])/g,(_,c)=>c.toUpperCase()),{...(Object.keys(inputs).length?{inputs:{...inputs,...Object.fromEntries(Object.keys(args).map(k=>[k,k==='provider'?dsl.field.text().oneOf(['gmail','yahoo','outlook','other']):t]))}}:Object.keys(args).length?{inputs:Object.fromEntries(Object.keys(args).map(k=>[k,k==='provider'?dsl.field.text().oneOf(['gmail','yahoo','outlook','other']):t]))}:{}),result});
  const i=dsl.intent.capabilityRequest(name,cap,{operation:name,...(Object.keys(inputs).length?{inputs}:{}),...(Object.keys(args).length?{arguments:args}:{}),resultTo:state,...extra});intents.push(i);return i;
 }
 const inventory=op(reader,'inventory',{},navRows,nav);
 const navigation=op(reader,'navigation',{},navRows,folderNav,{account});
 const choose=dsl.intent.selectFromCollection('choose-account',nav,account);intents.push(choose);
 const chooseFolder=dsl.intent.selectFromCollection('choose-folder',folderNav,folder);intents.push(chooseFolder);
 const chooseMessage=dsl.intent.selectFromCollection('choose-message',messages,selected);intents.push(chooseMessage);
 const chooseFile=dsl.intent.selectFromCollection('choose-attachment',files,file);intents.push(chooseFile);
 const mode=dsl.intent.selectView('view',view);intents.push(mode);
 // Search uses the observed mailbox destination, like Refresh. Unified Inbox
 // has no separate folder selection; do not require a nonempty folder argument.
 const list=op(reader,'list',{query:t},mailRows,messages,{account});
 const load=op(reader,'load-mailbox',{query:t},mailRows,messages,{account,folder});
 const next=op(reader,'next',{},mailRows,messages);
 const prev=op(reader,'previous',{},mailRows,messages);
 const refresh=op(reader,'refresh',{},mailRows,messages);
 const range=op(reader,'page',{},t,page);
 const read=op(reader,'read',{},detailShape,detail,{selected});
 const attachments=op(reader,'attachments',{},filesShape,files,{selected});
 const download=op(reader,'download',{},t,status,{selected,file});
 const back=op(reader,'back',{},viewShape,transition);
 const compose=op(reader,'compose',{},viewShape,transition);
 const reply=op(reader,'reply',{},viewShape,transition,{selected});
 const draftShape=dsl.field.record({from_email:t,to:t,subject:t,body:t,attachment_manifest:t});
 const draft=dsl.state.derived('compose-draft',draftShape);
 const prepare=op(reader,'prepare-draft',{},draftShape,draft);
 const sync=op(writer,'sync',{},t,status,{}, {confirmationRequired:false});
 const flag=op(writer,'flag',{kind:t.oneOf(['read','star'])},t,status,{selected},{confirmationRequired:false});
 // Opening is an explicit user action; mark-read is not the read/unread toggle.
 const markRead=op(writer,'mark-read',{},t,status,{selected},{confirmationRequired:false});
 const context=op(reader,'folder-context',{},folderContextShape,folderContext,{selected});
 const moveTarget=t.oneOf(['inbox','sent','drafts','spam']);
 const move=op(writer,'move-message',{target:moveTarget},t,status,{selected},{confirmationRequired:false});
 const trash=op(writer,'trash-message',{},t,status,{selected},{confirmationRequired:false});
 const restore=op(writer,'restore-message',{},t,status,{selected},{confirmationRequired:false});
 const purge=op(writer,'permanent-delete',{confirmation:t},t,status,{selected},{confirmationRequired:true});
 const setupMode=dsl.state.rendererLocal('account-setup',t.oneOf(['create','advanced','managed']),{initial:'create'});
 const pickSetup=dsl.intent.selectView('choose-setup',setupMode);intents.push(pickSetup);
 const createAtomic=op(writer,'create-atomic',{username:t},t,status,{}, {confirmationRequired:true});
 const provider=t.oneOf(['gmail','yahoo','outlook','other']);
 const providerMode=dsl.state.rendererLocal('email-provider',provider,{initial:'gmail'});
 const pickProvider=dsl.intent.selectView('choose-provider',providerMode);intents.push(pickProvider);
 const tls=t.oneOf(['tls','starttls']);
 const presetFields={email:t,password:t};
 const enrollFields={email:t,password:t,username:t,imap_host:t,imap_port:num,imap_tls_mode:tls,smtp_host:t,smtp_port:num,smtp_tls_mode:tls};
 const enroll=op(writer,'enroll',presetFields,t,status,{provider:providerMode}, {confirmationRequired:false});
 const enrollOther=op(writer,'enroll-other',enrollFields,t,status,{}, {confirmationRequired:false});
 const rfcDiscoverFields={coolify_url:t,password:t,server_uuid:t};
 const rfcDeployFields={...rfcDiscoverFields,project_uuid:t,environment_uuid:t,domain:t,mail_host:t,email:t};
 const rfcIdentityFields={server_id:t,email:t};
 const rfcChangeFields={...rfcIdentityFields,confirmation:t};
 const managedTitle=dsl.state.derived('managed-server-title',t,{initial:'My Mail Servers'});
 const managedConnectTitle=dsl.state.derived('managed-connect-title',t,{initial:'Connect a managed mailbox'});
 const rfcHelp=dsl.state.derived('rfc-help',t,{initial:'Managed mail: use a Coolify HTTPS URL and a token authorized for the selected server, including terminal permission. DNS and a valid certificate must already be available. Deploy first, then connect the initial mailbox. Existing external accounts never need a Coolify key.'});
 const rfcDiscover=op(writer,'rfc-coolify-discover',rfcDiscoverFields,t,status,{}, {confirmationRequired:false});
 const rfcDeploy=op(writer,'rfc-managed-deploy',rfcDeployFields,t,status,{}, {confirmationRequired:true});
 const rfcList=op(reader,'rfc-managed-list',{},t,status);
 const rfcIdentities=op(reader,'rfc-managed-identities',{server_id:t},t,status);
 const rfcInitial=op(writer,'rfc-managed-enroll-initial',rfcIdentityFields,t,status,{}, {confirmationRequired:false});
 const rfcCreate=op(writer,'rfc-managed-create',rfcChangeFields,t,status,{}, {confirmationRequired:true});
 const rfcReset=op(writer,'rfc-managed-reset',rfcChangeFields,t,status,{}, {confirmationRequired:true});
 const rfcPending=op(writer,'rfc-managed-enroll-pending',rfcIdentityFields,t,status,{}, {confirmationRequired:false});
 const rfcForget=op(writer,'rfc-managed-forget-authority',{server_id:t,confirmation:t},t,status,{}, {confirmationRequired:true});
 const rfcRestore=op(writer,'rfc-managed-restore-authority',{server_id:t,password:t},t,status,{}, {confirmationRequired:true});
 // Credential secrets remain in the modal/port, never in semantic state or receipts.
 const credentialAvailability=dsl.state.derived('credential-availability',t.oneOf(['available','repair','unavailable']),{initial:'unavailable'});
 const credentialTarget=dsl.state.derived('credential-target',t);
 const credentialResult=dsl.state.derived('credential-result',t);
 const credentialPendingShape=dsl.field.record({state:t,account:t,email:t});
 const credentialPending=dsl.state.derived('credential-pending',credentialPendingShape);
 const credentialCheck=op(reader,'credential-availability',{},t.oneOf(['available','repair','unavailable']),credentialAvailability,{account});
 const credentialOpen=op(reader,'change-credentials',{},t,credentialTarget,{account});
 const credentialRepair=op(reader,'update-credentials',{},t,credentialTarget,{account});
 const credentialReplace=op(writer,'rfc-cm05-replace',{account:t,email:t,ticket:t},t,credentialResult,{}, {confirmationRequired:false});
 const credentialChange=op(writer,'rfc-cm05-managed-change',{server_id:t,account:t,email:t,ticket:t},t,credentialResult,{}, {confirmationRequired:false});
 const credentialRecover=op(writer,'rfc-cm05-managed-recover',{server_id:t,account:t,email:t},t,credentialResult,{}, {confirmationRequired:false});
 const credentialStatus=op(reader,'rfc-cm05-managed-status',{server_id:t},credentialPendingShape,credentialPending);
 const sendFields={from_email:t,to:t,subject:t,body:t,attachment_manifest:t};
 const send=op(writer,'send',sendFields,t,status,{}, {confirmationRequired:true});
 const when=equals=>({state:view,equals});
 const concreteWhen={all:[when('reader'),{state:folderContext,equals:'concrete'}]};
 const trashWhen={all:[when('reader'),{state:folderContext,equals:'trash'}]};
 const createWhen={all:[when('add'),{state:setupMode,equals:'create'}]};
 const managedWhen={all:[when('add'),{state:setupMode,equals:'managed'}]};
 const advancedWhen={all:[when('add'),{state:setupMode,equals:'advanced'}]};
 const navigator=dsl.surface.region('navigation',{role:'navigation',priority:'secondary',prefer:{side:'start'},children:[
  dsl.surface.collection('mailboxes',{state:nav,key:'id',fields:['label'],select:choose,clearable:false}),
  dsl.surface.collection('selected-folders',{state:folderNav,key:'id',fields:['label'],select:chooseFolder,clearable:false})
 ]});
 const work=dsl.surface.region('workspace',{role:'main-workarea',priority:'primary',children:[
  dsl.surface.text('status',{value:status}),
  dsl.surface.action('choose-setup',{intent:pickSetup,label:'Account setup',when:when('add')}),
  dsl.surface.text('enrollment-information',{value:help,when:createWhen}),
  dsl.surface.form('create-atomic',{label:'Atomic Mail',fields:{username:t},defaults:{username:''},intent:createAtomic,submitLabel:'Create Atomic Mail address',resetControl:false,when:createWhen}),
  dsl.surface.text('advanced-information',{value:advancedHelp,when:advancedWhen}),
  dsl.surface.action('choose-provider',{intent:pickProvider,label:'Existing email provider',when:advancedWhen}),
  dsl.surface.text('outlook-information',{value:outlookHelp,when:{all:[when('add'),{state:setupMode,equals:'advanced'},{state:providerMode,equals:'outlook'}]}}),
  dsl.surface.form('add-account',{label:'Connect existing account',fields:presetFields,defaults:{email:'',password:''},intent:enroll,submitLabel:'Connect account',resetControl:false,when:{all:[when('add'),{state:setupMode,equals:'advanced'},{any:[{state:providerMode,equals:'gmail'},{state:providerMode,equals:'yahoo'}]}]}}),
  dsl.surface.form('add-other-account',{label:'Standard IMAP / SMTP server',fields:enrollFields,defaults:{email:'',password:'',username:'',imap_host:'',imap_port:993,imap_tls_mode:'tls',smtp_host:'',smtp_port:465,smtp_tls_mode:'tls'},intent:enrollOther,submitLabel:'Connect account',resetControl:false,when:{all:[when('add'),{state:setupMode,equals:'advanced'},{state:providerMode,equals:'other'}]}}),
  dsl.surface.text('managed-connect-host',{value:managedConnectTitle,when:managedWhen}),
  dsl.surface.text('managed-servers-host',{value:managedTitle,when:when('servers')}),
  dsl.surface.form('search-mail',{fields:{query:t},defaults:{query:''},intent:list,submitLabel:'Search mail',resetControl:false,when:when('mail')}),
  dsl.surface.action('compose',{intent:compose,label:'Compose',when:when('mail')}),
  dsl.surface.action('refresh',{intent:refresh,label:'Refresh',when:when('mail')}),
  dsl.surface.action('change-credentials',{intent:credentialOpen,label:'Change Credentials',when:{all:[when('mail'),{state:credentialAvailability,equals:'available'}]}}),
  dsl.surface.action('update-credentials',{intent:credentialRepair,label:'Update Credentials',when:{all:[when('mail'),{state:credentialAvailability,equals:'repair'}]}}),
  dsl.surface.action('sync',{intent:sync,label:'Synchronize',when:when('mail')}),
  dsl.surface.collection('message-list',{state:messages,key:'id',fields:['sender','subject','preview','date','account'],rowLayout:{identity:['sender','subject'],description:'preview',metadata:['date','account'],selectOnRow:true},select:chooseMessage,clearable:false,when:when('mail')}),
  dsl.surface.text('page',{value:page,when:when('mail')}),
  dsl.surface.action('previous',{intent:prev,label:'Previous page',when:when('mail')}),
  dsl.surface.action('next',{intent:next,label:'Next page',when:when('mail')}),
  dsl.surface.action('back-to-mail',{intent:back,label:'Back to mailbox',when:when('reader')}),
  dsl.surface.text('message-reader',{value:detail,when:when('reader')}),
  dsl.surface.collection('attachment-list',{state:files,key:'id',fields:['name'],select:chooseFile,clearable:false,when:when('reader')}),
  dsl.surface.action('download',{intent:download,label:'Download selected attachment',when:when('reader')}),
  dsl.surface.form('message-flag',{fields:{kind:t.oneOf(['read','star'])},intent:flag,submitLabel:'Change message flag',when:when('reader')}),
  dsl.surface.form('move-message',{label:'Move to folder',fields:{target:moveTarget},intent:move,submitLabel:'Move message',when:concreteWhen}),
  dsl.surface.action('trash-message',{intent:trash,label:'Move to Trash',when:concreteWhen}),
  dsl.surface.action('restore-message',{intent:restore,label:'Restore to Inbox',when:trashWhen}),
  dsl.surface.form('permanent-delete',{label:'Permanently delete (type DELETE)',fields:{confirmation:t},defaults:{confirmation:''},intent:purge,submitLabel:'Permanently delete',when:trashWhen}),
  dsl.surface.action('reply',{intent:reply,label:'Reply',when:when('reader')}),
  dsl.surface.action('cancel-compose',{intent:back,label:'Back to mailbox',when:when('compose')}),
  dsl.surface.form('compose-message',{fields:sendFields,defaults:{from_email:'',to:'',subject:'',body:'',attachment_manifest:''},intent:send,submitLabel:'Send message',acceptResult:Object.fromEntries(Object.keys(sendFields).map(k=>[k,{state:draft,pick:k,whenIntent:prepare}])),when:when('compose')})
 ]});
 const surface=dsl.surface.define('email',{purpose:'manage',root:dsl.surface.region('source',{children:[navigator,work]}),relations:[dsl.surface.relate(navigator,'selects',work)]});
 return {states:[nav,folderNav,account,folder,view,transition,messages,selected,folderContext,detail,files,file,status,page,draft,help,advancedHelp,outlookHelp,rfcHelp,managedTitle,managedConnectTitle,setupMode,providerMode,credentialAvailability,credentialTarget,credentialResult,credentialPending],capabilities:[reader,writer],intents,surfaces:[surface]};
});
