const {test}=require('node:test');const assert=require('node:assert/strict');
const {probe,target,template,mimeMatch}=require('../tools/mcel_email_gofer_blob_probe.js');
const CORE='urn:ietf:params:jmap:core',MAIL='urn:ietf:params:jmap:mail',BLOB='urn:ietf:params:jmap:blob';
const token='e30.'+Buffer.from(JSON.stringify({exp:Math.floor(Date.now()/1000)+120})).toString('base64url')+'.sig';
const input={token,account:'private-account',samples:[{id:'private-id',mid:'private-message-id'}]};
const raw=Buffer.from('Message-ID: <private-message-id>\r\nSubject: private subject\r\n\r\nprivate body');
const session={primaryAccounts:{[MAIL]:input.account},accounts:{[input.account]:{accountCapabilities:{[BLOB]:{}}}},capabilities:{[BLOB]:{}},apiUrl:'https://api.atomicmail.ai/jmap',downloadUrl:'https://api.atomicmail.ai/d/{accountId}/{blobId}/{name}?type={type}'};
function mock(status=200,sessionObject=session){return async(url,options)=>{assert.equal(options.redirect,'manual');assert.equal(options.headers.Authorization,'Bearer '+token);if(url.pathname==='/.well-known/jmap')return Response.json(sessionObject);if(url.pathname.startsWith('/d/'))return new Response(raw,{status});let p=JSON.parse(options.body),call=p.methodCalls[0];if(call[0]==='Email/get')return Response.json({methodResponses:[['Email/get',{accountId:input.account,list:[{id:'private-id',blobId:'private-blob',messageId:['private-message-id'],size:raw.length}]},'g']]});assert.deepEqual(p.using,[CORE,BLOB]);return Response.json({methodResponses:[['Blob/get',{accountId:input.account,list:[{id:'private-blob',size:raw.length,'data:asBase64':raw.toString('base64')}]},'b']]});};}
test('both paths verify identity without exposing private values',async()=>{let r=await probe(input,mock());assert.equal(r.samples[0].download.identity_match,true);assert.equal(r.samples[0].inline.identity_match,true);assert(!JSON.stringify(r).includes('private'));assert(!JSON.stringify(r).includes(token));});
test('http failure can distinguish working inline blob',async()=>{let r=await probe(input,mock(503));assert.equal(r.samples[0].download.http,503);assert.equal(r.samples[0].download.identity_match,false);assert.equal(r.samples[0].inline.identity_match,true);});
test('unapproved endpoints refused',async()=>{assert.throws(()=>target('https://api.atomicmail.ai.evil.test/'));let r=await probe(input,mock(200,{...session,downloadUrl:'https://evil.test/{blobId}'}));assert.equal(r.error,'ENDPOINT_OR_TEMPLATE_UNVERIFIED');});
test('invalid token never reaches network',async()=>{let r=await probe({...input,token:'invalid'},()=>{throw Error('unexpected');});assert.equal(r.error,'TOKEN_EXPIRED_OR_INVALID');});
test('template safely encodes path and media type',()=>{assert.equal(template('/d/{blobId}?type={type}',{blobId:'a/b',type:'message/rfc822'}).href,'https://api.atomicmail.ai/d/a%2Fb?type=message%2Frfc822');assert.equal(mimeMatch(raw,'other'),false);});
test('independent probe discovers sample without host SDK',async()=>{
  const aid='private-user@atomicmail.ai';
  const discovery={...session,primaryAccounts:{[MAIL]:aid},accounts:{[aid]:{accountCapabilities:{[BLOB]:{}}}}};
  const expectedRaw=raw;
  const r=await probe({token,expected:aid},async(url,options)=>{
    if(url.pathname==='/.well-known/jmap')return Response.json(discovery);
    if(url.pathname.startsWith('/d/'))return new Response(expectedRaw);
    const call=JSON.parse(options.body).methodCalls[0];
    if(call[0]==='Email/query')return Response.json({methodResponses:[['Email/query',{accountId:aid,ids:['private-id']},'q']]});
    if(call[0]==='Email/get')return Response.json({methodResponses:[['Email/get',{accountId:aid,list:[{id:'private-id',blobId:'private-blob',messageId:['private-message-id'],size:raw.length}]},'g']]});
    return Response.json({methodResponses:[['Blob/get',{accountId:aid,list:[{id:'private-blob',size:raw.length,'data:asBase64':raw.toString('base64')}]},'b']]});
  });
  assert.equal(r.samples[0].download.identity_match,true);
  assert.equal(r.samples[0].inline.identity_match,true);
  assert(!JSON.stringify(r).includes('private'));
});
test('independent probe rejects unverified account before reading messages',async()=>{
  let methods=[];
  const r=await probe({token,expected:'different@atomicmail.ai'},async(url,options)=>{
    if(url.pathname==='/.well-known/jmap')return Response.json(session);
    methods.push(JSON.parse(options.body).methodCalls[0][0]);
    return Response.json({methodResponses:[['Identity/get',{accountId:input.account,list:[{email:'other@atomicmail.ai'}]},'i']]});
  });
  assert.deepEqual(methods,['Identity/get']);assert.equal(r.error,'ACCOUNT_MISMATCH');
});
