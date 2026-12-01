// Read-only diagnostics. Never emit credentials, URLs, IDs, or message bytes.
const fs = require('node:fs');
const ORIGIN = 'https://api.atomicmail.ai';
const CORE='urn:ietf:params:jmap:core', MAIL='urn:ietf:params:jmap:mail', BLOB='urn:ietf:params:jmap:blob', SUBMISSION='urn:ietf:params:jmap:submission';
const LIMIT=8*1024*1024;
function target(raw) {
  const u=new URL(raw,ORIGIN);
  if(u.origin!==ORIGIN || u.username || u.password || u.hash) throw Error('ENDPOINT_NOT_ALLOWED');
  return u;
}
function template(raw, values) {
  const s=raw.replace(/\{([^{}]+)\}/g,(_,k)=>{
    if(!Object.hasOwn(values,k)) throw Error('UNKNOWN_TEMPLATE_VARIABLE');
    return encodeURIComponent(values[k]).replace(/[!'()*]/g,c=>'%'+c.charCodeAt(0).toString(16).toUpperCase());
  });
  if(/[{}]/.test(s)) throw Error('INVALID_TEMPLATE');
  return target(s);
}
// Local syntax/expiry screening only; this does not validate a signature or
// establish provider acceptance. Report no claims other than time remaining.
function tokenStatus(t, now=Date.now()/1000) {
  if(typeof t!=='string'||!t)return {valid:false,reason:'MISSING'};
  if(t.length>32768)return {valid:false,reason:'SIZE_LIMIT'};
  if(!/^[\w-]+\.[\w-]+\.[\w-]+$/.test(t))return {valid:false,reason:'JWT_FORMAT'};
  let claims;try{claims=JSON.parse(Buffer.from(t.split('.')[1],'base64url'));}catch{return {valid:false,reason:'JWT_PAYLOAD'};}
  if(!Number.isFinite(claims?.exp))return {valid:false,reason:'JWT_EXP_INVALID'};
  const seconds_remaining=Math.floor(claims.exp-now);
  if(claims.exp<=now)return {valid:false,reason:'EXPIRED',seconds_remaining};
  if(claims.exp<=now+5)return {valid:false,reason:'EXPIRY_MARGIN',seconds_remaining};
  return {valid:true,reason:'OK',seconds_remaining};
}
function validToken(t) {return tokenStatus(t).valid;}
function readCredential(dir,name){try{return fs.readFileSync(dir+name,'utf8').trim();}catch{return undefined;}}
function mimeMatch(raw, expected) {
  const h=raw.subarray(0,65536).toString('utf8').split(/\r?\n\r?\n/,1)[0].replace(/\r?\n[ \t]+/g,' ');
  const ids=[...h.matchAll(/^message-id:\s*([^\r\n]+)$/gim)];
  return ids.length===1 && ids[0][1].trim().replace(/^<|>$/g,'')===expected.replace(/^<|>$/g,'');
}
async function bounded(resp) {
  const chunks=[];let size=0;
  if(!resp.body)return Buffer.alloc(0);
  const r=resp.body.getReader();
  try {while(true){const {value,done}=await r.read();if(done)break;size+=value.length;if(size>LIMIT)throw Error('BODY_LIMIT');chunks.push(Buffer.from(value));}}
  finally {await r.cancel().catch(()=>{});}
  return Buffer.concat(chunks);
}
async function probe(input, fetcher=fetch, readToken=readCredential) {
  const result={};
  let token=input.token;
  if(input.slot){
    if(!/^[a-f0-9]{64}$/.test(input.slot))return {error:'INVALID_SLOT'};
    const dir='/data/mc-atomic-auth/'+input.slot+'/';
    token=readToken(dir,'capability.jwt');
    const session=readToken(dir,'session.jwt');
    const now=Date.now()/1000;
    result.token_gate={container_unix_seconds:now,capability:tokenStatus(token,now),session:tokenStatus(session,now)};
    if(result.token_gate.capability.valid)result.auth_source='cached-capability';
    else {
      if(!session)return {...result,error:'SESSION_UNAVAILABLE'};
      if(!result.token_gate.session.valid)return {...result,error:'SESSION_EXPIRED_OR_INVALID'};
      try {
        const resp=await fetcher('https://auth.atomicmail.ai/api/v1/capability',{method:'POST',headers:{Authorization:'Bearer '+session},redirect:'manual',signal:AbortSignal.timeout(12000)});
        result.mint={http:resp.status};
        const header=resp.headers.get('Authorization')||'';
        if(resp.body)await resp.body.cancel().catch(()=>{});
        token=/^Bearer (.+)$/i.exec(header)?.[1];
        if(!resp.ok||!validToken(token))return {...result,error:'MINT_FAILED'};
        result.auth_source='session-minted';
      }catch(e){return {...result,error:e.name==='TimeoutError'?'MINT_TIMEOUT':'MINT_TRANSPORT_FAILED'};}
    }
  }
  if(!validToken(token))return {...result,error:'TOKEN_EXPIRED_OR_INVALID'};
  async function call(url, body) {
    let resp;const start=Date.now();
    try {resp=await fetcher(target(url),{method:body?'POST':'GET',headers:{Authorization:'Bearer '+token,...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined,redirect:'manual',signal:AbortSignal.timeout(12000)});
      const info={http:resp.status,ms:Date.now()-start};
      if(!resp.ok){if(resp.body)await resp.body.cancel().catch(()=>{});return {info};}
      return {info,raw:await bounded(resp)};
    }catch(e){const codes=['ENOTFOUND','EAI_AGAIN','ECONNREFUSED','ECONNRESET','ETIMEDOUT','UND_ERR_CONNECT_TIMEOUT','CERT_HAS_EXPIRED','UNABLE_TO_VERIFY_LEAF_SIGNATURE','SELF_SIGNED_CERT_IN_CHAIN'];return {info:{error:codes.includes(e.cause?.code)?e.cause.code:(e.name==='TimeoutError'?'TIMEOUT':e.message==='BODY_LIMIT'?'BODY_LIMIT':e.message==='ENDPOINT_NOT_ALLOWED'?'ENDPOINT_NOT_ALLOWED':'REQUEST_FAILED'),ms:Date.now()-start}};}
  }
  function json(x){try{return JSON.parse(x.raw.toString());}catch{return null;}}
  const s=await call(ORIGIN+'/.well-known/jmap');result.session=s.info;const session=json(s);
  if(!session)return result;
  const aid=session.primaryAccounts?.[MAIL];
  if(typeof aid!=='string'||!aid||!Object.hasOwn(session.accounts||{},aid))return {...result,error:'ACCOUNT_MISMATCH'};
  if(input.account && aid!==input.account)return {...result,error:'ACCOUNT_MISMATCH'};
  if(!input.account&&!input.expected)return {...result,error:'ACCOUNT_BINDING_REQUIRED'};
  if(input.expected){
    const expected=input.expected.toLowerCase();
    if(!expected.endsWith('@atomicmail.ai'))return {...result,error:'ACCOUNT_BINDING_REQUIRED'};
    if(aid.toLowerCase()!==expected && aid.toLowerCase()!==expected.split('@')[0]){
      const identity=await call(session.apiUrl,{using:[CORE,MAIL,SUBMISSION],methodCalls:[['Identity/get',{accountId:aid,properties:['email']},'i']]});
      result.identity=identity.info;
      const rows=json(identity)?.methodResponses?.find(x=>x[0]==='Identity/get'&&x[2]==='i')?.[1];
      if(rows?.accountId!==aid||!Array.isArray(rows.list)||rows.list.filter(x=>String(x.email).toLowerCase()===expected).length!==1)return {...result,error:'ACCOUNT_MISMATCH'};
    }
  }
  // Read-only delivery witness; use the same authenticated account binding.
  if(typeof input.subject!=='string'||!/^MCEL (?:functional|attachment) [a-f0-9]{24}$/.test(input.subject))return {...result,error:'INVALID_TEST_SUBJECT'};
  let api;try{api=target(session.apiUrl);}catch{return {...result,error:'ENDPOINT_NOT_ALLOWED'};}
  const mailbox=await call(api,{using:[CORE,MAIL],methodCalls:[['Mailbox/get',{accountId:aid,properties:['id','role']},'m']]});
  result.mailboxes=mailbox.info;
  const boxes=json(mailbox)?.methodResponses?.find(x=>x[0]==='Mailbox/get'&&x[2]==='m')?.[1];
  if(boxes?.accountId!==aid||!Array.isArray(boxes.list))return {...result,error:'MAILBOX_INVENTORY_UNVERIFIED'};
  const roles={};for(const box of boxes.list){if(typeof box.id==='string'&&['inbox','sent','junk','trash','drafts'].includes(box.role))roles[box.id]=box.role;}
  const query=await call(api,{using:[CORE,MAIL],methodCalls:[['Email/query',{accountId:aid,filter:{subject:input.subject},limit:100,calculateTotal:true},'q']]});
  result.email_query=query.info;
  const q=json(query)?.methodResponses?.find(x=>x[0]==='Email/query'&&x[2]==='q')?.[1];
  if(q?.accountId!==aid||!Array.isArray(q.ids)||q.ids.some(x=>typeof x!=='string'))return {...result,error:'EMAIL_QUERY_UNVERIFIED'};
  result.query_count=q.ids.length;result.query_truncated=Number.isInteger(q.total)?q.total>q.ids.length:q.ids.length>=100;
  const folderWitness=input.folderWitness===true;
  if(folderWitness&&(typeof input.expectedMessageId!=='string'||!input.expectedMessageId||input.expectedMessageId.length>998||Object.hasOwn(input,'expectedRemoteId')&&(typeof input.expectedRemoteId!=='string'||!input.expectedRemoteId||input.expectedRemoteId.length>1000)))return {...result,error:'INVALID_FOLDER_WITNESS'};
  if(!q.ids.length){
    result.exact_matches=0;result.roles={};
    if(folderWitness&&input.expectedRemoteId&&!result.query_truncated){
      const direct=await call(api,{using:[CORE,MAIL],methodCalls:[['Email/get',{accountId:aid,ids:[input.expectedRemoteId],properties:['id','messageId']},'d']]});
      const rows=json(direct)?.methodResponses?.find(x=>x[0]==='Email/get'&&x[2]==='d')?.[1];
      if(rows?.accountId!==aid||!Array.isArray(rows.list)||!Array.isArray(rows.notFound))return {...result,error:'FOLDER_DELETE_WITNESS_UNVERIFIED'};
      result.deleted=rows.list.length===0&&rows.notFound.length===1&&rows.notFound[0]===input.expectedRemoteId;
    }
    return result;
  }
  const flagWitness=Object.hasOwn(input,'expectedMessageId')&&!folderWitness;
  if(flagWitness && (typeof input.expectedMessageId!=='string'||!input.expectedMessageId||input.expectedMessageId.length>998))return {...result,error:'INVALID_MESSAGE_ID_WITNESS'};
  const get=await call(api,{using:[CORE,MAIL],methodCalls:[['Email/get',{accountId:aid,ids:q.ids,properties:['id','subject','from','to','mailboxIds','messageId',...(flagWitness?['keywords']:[])]},'g']]});
  result.email_get=get.info;
  const rows=json(get)?.methodResponses?.find(x=>x[0]==='Email/get'&&x[2]==='g')?.[1];
  if(rows?.accountId!==aid||!Array.isArray(rows.list)||rows.list.length!==q.ids.length||new Set(rows.list.map(x=>x.id)).size!==q.ids.length||rows.list.some(x=>!q.ids.includes(x.id)))return {...result,error:'EMAIL_GET_UNVERIFIED'};
  const addr=(xs,email)=>Array.isArray(xs)&&xs.some(x=>String(x.email).toLowerCase()===email.toLowerCase());
  const matches=rows.list.filter(x=>x.subject===input.subject&&addr(x.from,input.sender)&&addr(x.to,input.recipient));
  result.exact_matches=matches.length;result.roles={};
  for(const row of matches){for(const [id,present] of Object.entries(row.mailboxIds||{})){if(present===true){const role=roles[id]||'other';result.roles[role]=(result.roles[role]||0)+1;}}}
  if(folderWitness){
    const normalize=x=>String(x).trim().replace(/^<|>$/g,'');
    const row=matches.length===1?matches[0]:null;
    if(result.query_truncated||!row||!Array.isArray(row.messageId)||row.messageId.length!==1||normalize(row.messageId[0])!==normalize(input.expectedMessageId)||!row.mailboxIds||typeof row.mailboxIds!=='object'||Array.isArray(row.mailboxIds)||Object.values(row.mailboxIds).some(v=>v!==true)||input.expectedRemoteId&&row.id!==input.expectedRemoteId)return {...result,error:'FOLDER_MESSAGE_BINDING_UNVERIFIED'};
    // Opaque provider ID is returned only for this explicitly requested witness,
    // consumed in memory by the acceptance harness, never included in reports.
    result.remote_id=row.id;result.deleted=false;
  }
  if(flagWitness){
    const normalize=x=>String(x).trim().replace(/^<|>$/g,'');
    const row=matches.length===1?matches[0]:null;
    if(result.query_truncated||!row||!Array.isArray(row.messageId)||row.messageId.length!==1||normalize(row.messageId[0])!==normalize(input.expectedMessageId)||result.roles.inbox!==1)return {...result,error:'FLAG_MESSAGE_BINDING_UNVERIFIED'};
    if(!row.keywords||typeof row.keywords!=='object'||Array.isArray(row.keywords)||Object.values(row.keywords).some(v=>v!==true))return {...result,error:'FLAG_KEYWORDS_UNVERIFIED'};
    result.seen=row.keywords['$seen']===true;
  }
  return result;
}
module.exports={probe,tokenStatus};
