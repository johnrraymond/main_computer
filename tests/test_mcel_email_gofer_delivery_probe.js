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
