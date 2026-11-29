// Existing-account session renewal diagnostic. Never register an inbox.
// The parent captures the token over stdout; do not run this helper directly.
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {spawnSync}=require('node:child_process');
function validToken(t, margin=5) {
  if(typeof t!=='string'||t.length>32768||! /^[\w-]+\.[\w-]+\.[\w-]+$/.test(t))return false;
  try{return JSON.parse(Buffer.from(t.split('.')[1],'base64url')).exp>Date.now()/1000+margin;}catch{return false;}
}
function readToken(dir,name){try{return fs.readFileSync(path.join(dir,name),'utf8').trim();}catch{return '';}}
function classify(text){
  const s=String(text||'').toLowerCase();
  if(/\b401\b|\b403\b|unauthorized|invalid api.?key|forbidden/.test(s))return 'AUTH_REJECTED';
  if(/\b429\b|rate.limit/.test(s))return 'RATE_LIMITED';
  if(/scrypt|proof.of.work|pow|challenge/.test(s))return 'CHALLENGE_OR_POW';
  if(/timeout|timed.out|fetch failed|enotfound|econn|network/.test(s))return 'TRANSPORT';
  return 'SDK_ERROR';
}
async function renew(input, {root='/data/mc-atomic-auth',run=spawnSync,fetcher=fetch,base=os.tmpdir()}={}) {
  if(!/^[a-f0-9]{64}$/.test(input.slot)||typeof input.expected!=='string'||!input.expected.endsWith('@atomicmail.ai'))return {error:'INVALID_BINDING'};
  let credential;
  try{
    const file=path.join(root,input.slot,'credentials.json');
    const stat=fs.statSync(file);if(!stat.isFile()||stat.size>65536)return {error:'CREDENTIAL_INVALID'};
    credential=JSON.parse(fs.readFileSync(file,'utf8'));
  }catch{return {error:'CREDENTIAL_UNAVAILABLE'};}
  if(typeof credential.apiKey!=='string'||!credential.apiKey||credential.apiKey.length>32768)return {error:'CREDENTIAL_INVALID'};
  const ids=['inbox','inboxId'].filter(k=>Object.hasOwn(credential,k)).map(k=>credential[k]);
  if(!ids.length||ids.some(id=>typeof id!=='string'||![input.expected,input.expected.split('@')[0]].includes(id.toLowerCase())))return {error:'CREDENTIAL_IDENTITY_MISMATCH'};
  let dir;const report={};
  try{
    dir=fs.mkdtempSync(path.join(base,'mc-atomic-auth-'));
    fs.chmodSync(dir,0o700);
    // Existing account credential only; explicitly pin endpoint configuration.
    const saved={apiKey:credential.apiKey,inboxId:ids[0],inbox:ids[0]};
    fs.writeFileSync(path.join(dir,'credentials.json'),JSON.stringify(saved),{mode:0o600});
    fs.writeFileSync(path.join(dir,'probe.json'),JSON.stringify({using:['urn:ietf:params:jmap:core','urn:ietf:params:jmap:mail'],methodCalls:[['Mailbox/get',{accountId:'$ACCOUNT_ID',properties:['id']},'probe']]}),{mode:0o600});
    const env=Object.fromEntries(Object.entries(process.env).filter(([key])=>!key.startsWith('ATOMIC_MAIL_')));
    Object.assign(env,{ATOMIC_MAIL_CREDENTIALS_DIR:dir,ATOMIC_MAIL_AUTH_URL:'https://auth.atomicmail.ai',ATOMIC_MAIL_API_URL:'https://api.atomicmail.ai'});
    const start=Date.now();
    const r=run('/usr/local/bin/atomicmail',['jmap_request','--ops-file',path.join(dir,'probe.json')],{cwd:dir,env,encoding:'utf8',timeout:120000,killSignal:'SIGKILL',maxBuffer:1024*1024,stdio:['ignore','pipe','pipe']});
    report.sdk={ms:Date.now()-start,result:r.error?.code==='ETIMEDOUT'?'TIMEOUT':r.status===0?'OK':classify((r.stdout||'')+'\n'+(r.stderr||''))};
    const session=readToken(dir,'session.jwt');let token=readToken(dir,'capability.jwt');
    report.session_valid=validToken(session);report.capability_valid=validToken(token,25);
    // A JMAP read can fail after successful session renewal. Test the
    // authentication artifact independently rather than discarding that evidence.
    if(!report.capability_valid&&report.session_valid){
      const t=Date.now();
      try{
        const res=await fetcher('https://auth.atomicmail.ai/api/v1/capability',{method:'POST',headers:{Authorization:'Bearer '+session},redirect:'manual',signal:AbortSignal.timeout(12000)});
        report.mint={http:res.status,ms:Date.now()-t};
        token=/^Bearer (.+)$/i.exec(res.headers.get('Authorization')||'')?.[1];
        if(res.body)await res.body.cancel().catch(()=>{});
        if(!res.ok)token='';
      }catch{report.mint={error:'TRANSPORT',ms:Date.now()-t};token='';}
    }
    if(!validToken(token,25))return {...report,error:'SESSION_RENEWAL_NOT_VERIFIED'};
    return {...report,capability_valid:true,token};
  }catch{return {...report,error:'RENEWAL_EXECUTION_FAILED'};}
  finally{if(dir)fs.rmSync(dir,{recursive:true,force:true});}
}
module.exports={renew,validToken};
