const {test}=require('node:test');const assert=require('node:assert/strict');
const {probe}=require('../tools/mcel_email_gofer_delivery_probe.js');
const token='e30.'+Buffer.from(JSON.stringify({exp:Date.now()/1000+1000})).toString('base64url')+'.sig';
const aid='a@atomicmail.ai', recipient='b@atomicmail.ai', subject='MCEL functional '+'a'.repeat(24);
const MAIL='urn:ietf:params:jmap:mail';
function fixture({rows=[],ids=rows.map(x=>x.id),total=ids.length,account=aid,queryError=false,expectedSubject=subject}={}){
 return async (url,opts)=>{
  let value;
  if(!opts.body)value={primaryAccounts:{[MAIL]:aid},accounts:{[aid]:{}},apiUrl:'https://api.atomicmail.ai/jmap'};
  else {const [[method,args,tag]]=JSON.parse(opts.body).methodCalls;
   assert.equal(args.accountId,aid);
   let payload;
   if(method==='Mailbox/get')payload={accountId:aid,list:[{id:'in',role:'inbox'},{id:'s',role:'sent'}]};
   else if(method==='Email/query'){assert.equal(args.filter.subject,expectedSubject);payload={accountId:account,ids,total};if(queryError)return new Response('{}',{status:503});}
   else if(method==='Email/get')payload={accountId:aid,list:rows};else throw Error('unexpected method');
   value={methodResponses:[[method,payload,tag]]};
  }
  return new Response(JSON.stringify(value),{status:200});
 };
}
const input={token,expected:aid,sender:aid,recipient,subject};
const exact={id:'1',subject,from:[{email:aid}],to:[{email:recipient}],mailboxIds:{s:true},messageId:['private']};
test('exact sender recipient and mailbox role; no IDs or addresses in output',async()=>{
 const x=await probe(input,fixture({rows:[exact,{...exact,id:'2',subject:'other'}]}));assert.equal(x.exact_matches,1);assert.deepEqual(x.roles,{sent:1});assert(!JSON.stringify(x).includes('private'));assert(!JSON.stringify(x).includes(aid));
});
test('empty verified query',async()=>{const x=await probe(input,fixture());assert.equal(x.exact_matches,0);assert.equal(x.query_truncated,false);});
test('wrong account or failed query is not an empty result',async()=>{for(const opts of [{account:'other'},{queryError:true}]){const x=await probe(input,fixture(opts));assert.equal(x.error,'EMAIL_QUERY_UNVERIFIED');assert.equal(x.exact_matches,undefined);}});
test('truncated provider search is marked',async()=>{const x=await probe(input,fixture({rows:[exact],total:101}));assert.equal(x.query_truncated,true);});
test('malformed result cannot establish delivery',async()=>{const x=await probe(input,fixture({ids:['1'],rows:[]}));assert.equal(x.error,'EMAIL_GET_UNVERIFIED');});
test('wrong recipient is not accepted',async()=>{const x=await probe(input,fixture({rows:[{...exact,to:[{email:'other@example.test'}]}]}));assert.equal(x.exact_matches,0);});

test('attachment subject reaches remote query with exact match',async()=>{const attachment='MCEL attachment '+'b'.repeat(24);const x=await probe({...input,subject:attachment},fixture({rows:[{...exact,subject:attachment}],expectedSubject:attachment}));assert.equal(x.exact_matches,1);assert.deepEqual(x.roles,{sent:1});});
test('non-fixture subjects remain refused',async()=>{for(const value of ['MCEL attachment bad','MCEL anything '+'a'.repeat(24),'arbitrary private subject']){const x=await probe({...input,subject:value},fixture());assert.equal(x.error,'INVALID_TEST_SUBJECT');}});

test('read witness checks exact inbox message id and seen keyword',async()=>{
 const f={...exact,mailboxIds:{in:true},keywords:{$seen:true}};
 const x=await probe({...input,expectedMessageId:'private'},fixture({rows:[f]}));assert.equal(x.seen,true);assert(!JSON.stringify(x).includes('private'));
 const y=await probe({...input,expectedMessageId:'private'},fixture({rows:[{...f,keywords:{}}]}));assert.equal(y.seen,false);
});
test('flag witness rejects mismatched identity, folder, missing keywords and truncation',async()=>{
 const f={...exact,mailboxIds:{in:true},keywords:{$seen:true}};
 for(const opts of [{rows:[{...f,messageId:['wrong']}]},{rows:[exact]},{rows:[{...f,keywords:null}]},{rows:[f],total:101},{rows:[{...f,keywords:{$seen:false}}]}]){
  const x=await probe({...input,expectedMessageId:'private'},fixture(opts));assert(x.error);assert.equal(x.seen,undefined);
 }
});

test('folder witness binds original ID and role, not just subject',async()=>{
 const f={...exact,mailboxIds:{in:true}};const x=await probe({...input,folderWitness:true,expectedMessageId:'private'},fixture({rows:[f]}));assert.equal(x.remote_id,'1');assert.deepEqual(x.roles,{inbox:1});
 const y=await probe({...input,folderWitness:true,expectedMessageId:'private',expectedRemoteId:'wrong'},fixture({rows:[f]}));assert.equal(y.error,'FOLDER_MESSAGE_BINDING_UNVERIFIED');
});
test('permanent deletion needs exact remote notFound, not empty subject search',async()=>{
 const base=fixture();const args={...input,folderWitness:true,expectedMessageId:'private',expectedRemoteId:'original'};
 for(const found of [true,false]){
   const f=async(url,opts)=>{if(opts.body){const [[m,a,t]]=JSON.parse(opts.body).methodCalls;if(m==='Email/get'){assert.deepEqual(a.ids,['original']);return new Response(JSON.stringify({methodResponses:[[m,{accountId:aid,list:found?[{id:'original'}]:[],notFound:found?[]:['original']},t]]}),{status:200});}}return base(url,opts);};
   const x=await probe(args,f);assert.equal(x.deleted,!found);
 }
});

const {tokenStatus}=require('../tools/mcel_email_gofer_delivery_probe.js');
const jwt=exp=>'e30.'+Buffer.from(JSON.stringify({exp})).toString('base64url')+'.sig';
test('local token gate distinguishes syntax, expiry and margin',()=>{
 assert.equal(tokenStatus(undefined,100).reason,'MISSING');
 assert.equal(tokenStatus('bad',100).reason,'JWT_FORMAT');
 assert.equal(tokenStatus(jwt('200'),100).reason,'JWT_EXP_INVALID');
 assert.equal(tokenStatus(jwt(99),100).reason,'EXPIRED');
 assert.equal(tokenStatus(jwt(104),100).reason,'EXPIRY_MARGIN');
 assert.deepEqual(tokenStatus(jwt(110),100),{valid:true,reason:'OK',seconds_remaining:10});
});
test('expired slot witness reports local failure before network and leaks no JWT',async()=>{
 const expired=jwt(1);let requests=0;
 const result=await probe({...input,slot:'b'.repeat(64)},async()=>{requests++;throw Error('unexpected');},()=>expired);
 assert.equal(requests,0);assert.equal(result.error,'SESSION_EXPIRED_OR_INVALID');
 assert.equal(result.token_gate.session.reason,'EXPIRED');assert.equal(result.token_gate.capability.reason,'EXPIRED');
 assert(Number.isFinite(result.token_gate.container_unix_seconds));assert(!JSON.stringify(result).includes(expired));
});
test('valid cached capability reaches provider even if session expired',async()=>{
 const result=await probe({...input,slot:'b'.repeat(64)},fixture({rows:[exact]}),(_dir,name)=>name==='session.jwt'?jwt(1):token);
 assert.equal(result.auth_source,'cached-capability');assert.equal(result.token_gate.session.reason,'EXPIRED');assert.equal(result.exact_matches,1);
});
test('provider rejection is distinct from local token gate',async()=>{
 const result=await probe({...input,slot:'b'.repeat(64)},async()=>new Response('{}',{status:401}),()=>token);
 assert.equal(result.token_gate.capability.valid,true);assert.equal(result.session.http,401);assert.equal(result.error,undefined);
});
