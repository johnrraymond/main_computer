const {test}=require('node:test');const assert=require('node:assert/strict');
const {probe}=require('../tools/mcel_email_gofer_delivery_probe.js');
const token='e30.'+Buffer.from(JSON.stringify({exp:Date.now()/1000+1000})).toString('base64url')+'.sig';
const aid='sender@atomicmail.ai', MAIL='urn:ietf:params:jmap:mail', SUB='urn:ietf:params:jmap:submission';
function fixture({list=[], account=aid, sub=aid, fail=false}={}) {return async (url,opts)=>{
 assert.equal(new URL(url).origin,'https://api.atomicmail.ai');
 let value;
 if(!opts.body)value={primaryAccounts:{[MAIL]:aid,[SUB]:sub},accounts:{[aid]:{accountCapabilities:{[SUB]:{}}}},capabilities:{[SUB]:{}},apiUrl:'https://api.atomicmail.ai/jmap'};
 else {const [[method,args,tag]]=JSON.parse(opts.body).methodCalls;assert.equal(args.accountId,aid);
  if(method==='Identity/get') value={methodResponses:[[fail?'error':method,fail?{type:'forbidden'}:{accountId:account,list},tag]]};
  else if(method==='Mailbox/get')value={methodResponses:[[method,{accountId:aid,list:[{id:'private-in',role:'inbox'},{id:'private-sent',role:'sent'}]},tag]]};
  else assert.fail('unexpected method');}
 return new Response(JSON.stringify(value));};}
const input={token,expected:aid,identityOnly:true};
test('exact identity and mailbox role counts, no addresses or identifiers',async()=>{const r=await probe(input,fixture({list:[{id:'private-id',email:aid}]}));assert.equal(r.identities.exact_with_id,1);assert.equal(r.binding.identity_matches_address,true);assert.deepEqual(r.mailbox_roles,{inbox:1,sent:1});assert(!JSON.stringify(r).includes(aid));assert(!JSON.stringify(r).includes('private'));});
test('empty identity list does not become an authorization',async()=>{const r=await probe(input,fixture());assert.equal(r.identities.count,0);assert.equal(r.binding.identity_matches_address,false);});
test('local-part, wildcard and missing ID differentiated',async()=>{const r=await probe(input,fixture({list:[{id:'a',email:'sender'},{id:'b',email:'*@atomicmail.ai'},{email:aid}]}));assert.equal(r.identities.local_part_only,1);assert.equal(r.identities.whole_domain,1);assert.equal(r.identities.exact_with_id,0);});
test('invalid identity account never accepted',async()=>{const r=await probe(input,fixture({account:'other',list:[{id:'a',email:aid}]}));assert.equal(r.identity_unverified,true);assert.equal(r.identities,undefined);});
test('method error distinct from empty list and submission account mismatch',async()=>{const r=await probe(input,fixture({fail:true,sub:'other'}));assert.equal(r.identity_method_error,'forbidden');assert.equal(r.binding.submission_account_matches_mail,false);});
