const {test}=require('node:test');const assert=require('node:assert/strict');
const {probe}=require('../tools/mcel_email_gofer_delivery_probe.js');
const aid='a@atomicmail.ai',MAIL='urn:ietf:params:jmap:mail';
const token='e30.'+Buffer.from(JSON.stringify({exp:Date.now()/1000+1000})).toString('base64url')+'.sig';
function fixture({forbidden=false,bad=false}={}) {return async (url,opts)=>{
 let value;if(!opts.body)value={primaryAccounts:{[MAIL]:aid},accounts:{[aid]:{}},apiUrl:'https://api.atomicmail.ai/jmap'};
 else {const [[method,args,tag]]=JSON.parse(opts.body).methodCalls;assert.equal(args.accountId,aid);assert.ok(/^(Mailbox|Email)\/(get|changes)$/.test(method));
 let payload;if(method.endsWith('/get'))payload={accountId:aid,state:'private-state',list:[]};else {assert.equal(args.sinceState,'private-state');payload={accountId:aid,oldState:bad?'wrong':'private-state',newState:'new-private-state',hasMoreChanges:false,created:[],updated:[],destroyed:[]};}
 value={methodResponses:[forbidden&&method.endsWith('/changes')?['error',{type:'forbiddenMethod',description:'private detail'},tag]:[method,payload,tag]]};}
 return new Response(JSON.stringify(value),{status:200});};}
const input={token,expected:aid,syncOnly:true};
test('verified changes without exposing state',async()=>{const x=await probe(input,fixture());assert.equal(x['Mailbox/changes'].verified,true);assert.equal(x['Email/changes'].verified,true);assert(!JSON.stringify(x).includes('private-state'));});
test('method rejection distinguished from HTTP success',async()=>{const x=await probe(input,fixture({forbidden:true}));assert.equal(x['Email/changes'].http,200);assert.equal(x['Email/changes'].method_error,'forbiddenMethod');assert(!JSON.stringify(x).includes('private detail'));});
test('wrong state is not verified',async()=>{const x=await probe(input,fixture({bad:true}));assert.equal(x['Mailbox/changes'].verified,false);});
