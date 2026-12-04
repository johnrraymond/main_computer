"use strict";
/* Email credential modal subprogram. The MCEL engine owns modal geometry,
 * focus and dismissal; the semantic port owns effect admission. Passwords
 * live only in ephemeral input/port state, never in semantic IR or receipts. */
(function(global){
 const definition=()=>global.McelSemanticModalSubprogram.define({id:'email-credentials',geometry:{minimumWidth:340,minimumHeight:470,preferredWidth:550,preferredHeight:570,maximumRequestedWidthPercent:90,maximumRequestedHeightPercent:90},regions:[{id:'header',budget:'fixed',height:124,overflow:'wrap'},{id:'details',budget:'flexible',minimumHeight:260,overflow:'scroll'},{id:'actions',budget:'fixed',height:82,overflow:'wrap'}]});
 function mount(root,host){
  const doc=root.ownerDocument;
  let target=null,mode='',busy=false,disposed=false,priorInert=false,priorFocus=null,attempt=0;
  const modal=global.McelSemanticModalSubprogram.create({definition:definition(),document:doc,root:doc.body,onDismiss:()=>{wipe();root.inert=priorInert;if(priorFocus?.isConnected)priorFocus.focus({preventScroll:true});priorFocus=null;target=null;mode='';}});
  modal.element.dataset.mcelPresentation='expert';
  modal.panel.setAttribute('aria-label','Email credentials');
  const make=(tag,attrs={},text='')=>{const el=doc.createElement(tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);el.textContent=text;return el;};
  const title=make('h3'),address=make('div',{'data-credential-address':''});modal.region('header').append(title,address);
  const form=make('form',{'aria-label':'Credential replacement',autocomplete:'off','data-mcel-credential-form':'','data-mcel-form-pattern':'credential-replacement'});
  const help=make('p'),status=make('output',{role:'status','aria-live':'polite','data-credential-status':''});
  function field(name,label){const wrap=make('label',{'data-field':name},label);const input=make('input',{name,type:'password',autocomplete:'new-password',maxlength:'4096'});wrap.append(input);return {wrap,input};}
  const pw=field('password','New password'),confirm=field('confirmation_password','Confirm new password'),smtp=field('smtp_password','Separate SMTP password (if required)');
  const hint=make('p',{},'Messages, folders and the existing account are retained.');
  form.append(help,pw.wrap,confirm.wrap,smtp.wrap,hint,status);modal.region('details').append(form);
  const submit=make('button',{type:'submit',form:'email-credential-form','data-credential-submit':''},'Verify & Save');form.id='email-credential-form';
  const close=make('button',{type:'button'},'Cancel');modal.region('actions').append(submit,close);
  function wipe(){for(const f of [pw,confirm,smtp])f.input.value='';}
  function setStatus(text,phase){status.textContent=text;modal.element.dataset.credentialPhase=phase;}
  function setBusy(value){busy=value;modal.panel.setAttribute('aria-busy',String(value));submit.disabled=value;for(const f of [pw,confirm,smtp])f.input.disabled=value;close.textContent=value?'Dismiss':'Cancel';}
  function show(t,m){if(disposed||busy||modal.isOpen())return false;target=Object.freeze({...t});mode=m;attempt++;wipe();priorInert=root.inert;priorFocus=doc.activeElement;modal.show();root.inert=true;address.textContent=t.email||'Managed mail server';return true;}
  function configure(m){mode=m;const local=m==='local',change=m==='managed',recover=m==='recover';title.textContent=local?'Change Credentials':change?'Change Mailbox Password':recover?'Recover Credential Change':'Credential Transaction Status';help.textContent=local?'Enter the current provider password or app password. Both connections are tested before replacement.':change?'Change the remote mailbox password and update its linked Gofer account together.':recover?'A previous managed password change is incomplete. Recover using the protected staged credentials; the remote reset will not be repeated.':'Checking the existing managed transaction.';pw.wrap.hidden=!(local||change);confirm.wrap.hidden=!(local||change);smtp.wrap.hidden=!local;submit.hidden=!(local||change||recover);submit.textContent=local?'Verify & Save':change?'Change Password':'Recover';submit.dataset.intent=local?'intent:rfc-cm05-replace':change?'intent:rfc-cm05-managed-change':recover?'intent:rfc-cm05-managed-recover':'';}
  function openLocal(t){if(!t||!show(t,'local'))return;configure('local');setBusy(false);setStatus('','READY');pw.input.focus();}
  async function openManaged(server,email,account){
   if(!show({server_id:server,email,account},'status'))return;
   const turn=attempt;configure('status');setBusy(true);setStatus('Checking pending credential operations…','CHECKING');
   try{const pending=await host.status(server);if(!modal.isOpen()||turn!==attempt)return;
    if(pending.state!=='NONE'){
     // Rebind only from the authenticated transaction projection. Never guess
     // which mailbox an incomplete server-level transaction belongs to.
     const a=host.account(pending.account);if(!a||a.email!==pending.email)throw Error('Recovery account is not in the observed inventory. Reopen Email after refreshing accounts.');
     target=Object.freeze({server_id:server,account:a.account,email:a.email});address.textContent=a.email;configure('recover');setStatus('Recovery required: '+pending.state,'RECOVERY_REQUIRED');
    }else if(account&&email){target=Object.freeze({server_id:server,account,email});configure('managed');setStatus('','READY');}
    else{setStatus('No pending credential transaction.','NONE');}
   }catch(e){if(modal.isOpen()&&turn===attempt)setStatus(safe(e),'FAILED');}
   finally{setBusy(false);if(modal.isOpen()&&turn===attempt&&mode==='managed')pw.input.focus();}
  }
  const safe=e=>{const v=String(e?.message||'');return /^[A-Z][A-Z_0-9]{1,140}$/.test(v)?v:['Credential outcome unverified','Email service unavailable','Mail operation refused','Recovery account is not in the observed inventory. Reopen Email after refreshing accounts.'].includes(v)?v:'Credential operation unavailable; verify the current state before retrying.';};
  close.addEventListener('click',()=>modal.dismiss());
  form.addEventListener('submit',async e=>{e.preventDefault();if(busy||!target||!['local','managed','recover'].includes(mode)||submit.hidden)return;
   const t=target,m=mode,turn=attempt;let secret=pw.input.value,second=smtp.input.value,ticket=null;
   if(m!=='recover'&&(!secret||secret!==confirm.input.value||/[\r\n\0]/.test(secret+second))){setStatus('Enter matching nonempty passwords.','INVALID');return;}
   const action=m==='local'?'rfc-cm05-replace':m==='managed'?'rfc-cm05-managed-change':'rfc-cm05-managed-recover';
   setBusy(true);setStatus(m==='recover'?'Recovering existing transaction…':'Verifying and updating credentials…','SUBMITTING');
   try{if(m!=='recover')ticket=host.stage(action,t,secret,m==='local'?second:'');wipe();secret=second='';await host.mutate(action,t,ticket);if(modal.isOpen()&&turn===attempt){setStatus('Credentials verified and saved.','VERIFIED');submit.hidden=true;pw.wrap.hidden=confirm.wrap.hidden=smtp.wrap.hidden=true;close.textContent='Close';}host.notice('Credentials verified and saved.');}
   catch(e){const message=safe(e);if(modal.isOpen()&&turn===attempt){setStatus(message,'FAILED');if(m!=='local'||message!=='EMAIL_CM05A_CANDIDATE_AUTHENTICATION_REFUSED'){submit.hidden=true;pw.wrap.hidden=confirm.wrap.hidden=smtp.wrap.hidden=true;}}host.notice('Credential operation: '+message+' · Reopen to verify or recover; no automatic retry.');}
   finally{if(ticket)host.clear(ticket);wipe();secret=second='';setBusy(false);if(submit.hidden)close.textContent='Close';}
  });
  return Object.freeze({openLocal,openManaged,isBusy:()=>busy,isOpen:modal.isOpen,dispose(){disposed=true;wipe();modal.dispose();}});
 }
 global.McelSemanticEmailCredentialModal=Object.freeze({mount});
})(window);
