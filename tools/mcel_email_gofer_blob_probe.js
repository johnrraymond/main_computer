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
function validToken(t) {
  if(typeof t!=='string' || t.length>32768 || !/^[\w-]+\.[\w-]+\.[\w-]+$/.test(t)) return false;
  try {return JSON.parse(Buffer.from(t.split('.')[1],'base64url')).exp>Date.now()/1000+5;}catch{return false;}
}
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
async function probe(input, fetcher=fetch) {
  const result={};
  let token=input.token;
  if(input.slot){
    if(!/^[a-f0-9]{64}$/.test(input.slot))return {error:'INVALID_SLOT'};
    const dir='/data/mc-atomic-auth/'+input.slot+'/';
    try{token=fs.readFileSync(dir+'capability.jwt','utf8').trim();}catch{}
    if(validToken(token))result.auth_source='cached-capability';
    else {
      let session;try{session=fs.readFileSync(dir+'session.jwt','utf8').trim();}catch{return {error:'SESSION_UNAVAILABLE'};}
      if(!validToken(session))return {error:'SESSION_EXPIRED_OR_INVALID'};
      try {
        const resp=await fetcher('https://auth.atomicmail.ai/api/v1/capability',{method:'POST',headers:{Authorization:'Bearer '+session},redirect:'manual',signal:AbortSignal.timeout(12000)});
        result.mint={http:resp.status};
        const header=resp.headers.get('Authorization')||'';
        if(resp.body)await resp.body.cancel().catch(()=>{});
        token=/^Bearer (.+)$/i.exec(header)?.[1];
        if(!resp.ok||!validToken(token))return {...result,error:'MINT_FAILED'};
        result.auth_source='session-minted';
      }catch(e){return {error:e.name==='TimeoutError'?'MINT_TIMEOUT':'MINT_TRANSPORT_FAILED'};}
    }
  }
  if(!validToken(token))return {error:'TOKEN_EXPIRED_OR_INVALID'};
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
  result.blob_capability=Object.hasOwn(session.capabilities||{},BLOB)&&Object.hasOwn(session.accounts[aid].accountCapabilities||{},BLOB);
  let api, download;
  try{api=target(session.apiUrl);download=session.downloadUrl;if(typeof download!=='string'||!download)throw Error();template(download,{accountId:aid,blobId:'probe',name:'probe.eml',type:'message/rfc822'});}catch{return {...result,error:'ENDPOINT_OR_TEMPLATE_UNVERIFIED'};}
  let samples=input.samples;
  if(!samples){
    // Discover one sample within this independently identity-checked session.
    // No prerequisite host SDK call; all network operations are individually bounded.
    const query=await call(api,{using:[CORE,MAIL],methodCalls:[['Email/query',{accountId:aid,limit:1,sort:[{property:'receivedAt',isAscending:false}]},'q']]});
    result.email_query=query.info;
    const row=json(query)?.methodResponses?.find(x=>x[0]==='Email/query'&&x[2]==='q')?.[1];
    if(row?.accountId!==aid||!Array.isArray(row.ids)||row.ids.length!==1||typeof row.ids[0]!=='string')return {...result,error:'EMAIL_QUERY_UNVERIFIED_OR_EMPTY'};
    samples=[{id:row.ids[0]}];
  }
  const q=await call(api,{using:[CORE,MAIL],methodCalls:[['Email/get',{accountId:aid,ids:samples.map(x=>x.id),properties:['id','blobId','messageId','size']},'g']]});
  result.email_get=q.info;const rows=json(q)?.methodResponses?.find(x=>x[0]==='Email/get'&&x[2]==='g')?.[1];
  if(!rows||rows.accountId!==aid||!Array.isArray(rows.list))return {...result,error:'EMAIL_GET_UNVERIFIED'};
  result.samples=[];
  for(const sample of samples){
    const row=rows.list.find(x=>x.id===sample.id);const out={};result.samples.push(out);
    const mid=sample.mid||(Array.isArray(row?.messageId)&&row.messageId.length===1&&row.messageId[0]);
    if(!row||typeof mid!=='string'||!mid||typeof row.blobId!=='string'||!row.blobId||!row.messageId?.includes(mid)){out.error='BLOB_ID_OR_MESSAGE_ID_UNVERIFIED';continue;}
    if(row.size>LIMIT){out.error='SAMPLE_TOO_LARGE';continue;}
    // Same RFC 6570 expansion and content type as Gofer.
    const d=await call(template(download,{accountId:aid,blobId:row.blobId,name:row.blobId,type:'message/rfc822'}));
    out.download={...d.info,identity_match:!!d.raw&&mimeMatch(d.raw,mid)};
    if(result.blob_capability){
      const b=await call(api,{using:[CORE,BLOB],methodCalls:[['Blob/get',{accountId:aid,ids:[row.blobId],properties:['data:asBase64','size']},'b']]});
      const blob=json(b)?.methodResponses?.find(x=>x[0]==='Blob/get'&&x[2]==='b')?.[1];
      const entry=blob?.accountId===aid&&blob.list?.find(x=>x.id===row.blobId);
      let raw=null;if(entry&&typeof entry['data:asBase64']==='string'){const v=entry['data:asBase64'];if(/^[A-Za-z0-9+/]*={0,2}$/.test(v))raw=Buffer.from(v,'base64');}
      out.inline={...b.info,identity_match:!!raw&&raw.length===entry.size&&mimeMatch(raw,mid),not_found:!!blob?.notFound?.includes(row.blobId)};
    }
  }
  return result;
}
module.exports={probe,target,template,mimeMatch};
if(require.main===module)probe(JSON.parse(fs.readFileSync(0,'utf8'))).then(r=>console.log(JSON.stringify(r))).catch(()=>console.log(JSON.stringify({error:'PROBE_FAILED'})));
