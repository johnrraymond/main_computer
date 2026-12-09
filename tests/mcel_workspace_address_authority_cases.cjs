const assert=require('node:assert/strict'),fs=require('node:fs');
require('../main_computer/web/applications/scripts/mcel-resource-navigation.js');
const {create,schema,workspaceAddress}=globalThis.McelResourceNavigation;
const [mode,path]=process.argv.slice(2);
if(mode==='codec'){
 const inputs=JSON.parse(fs.readFileSync(0,'utf8'));
 console.log(JSON.stringify(inputs.map(([id,href])=>{try{return workspaceAddress(id,href)}catch{return null}})));
}else{
 const catalog={schema,routes:{'file-explorer':'/applications/file-explorer',onlyoffice:'/applications/onlyoffice','chat-console':'/applications/chat-console'},fileHandlers:{spreadsheet:'onlyoffice'},slots:{onlyoffice:{first:['chat-console'],second:['chat-console']}}};
 const a='/applications/onlyoffice?workbook=A.xlsx',b='/applications/onlyoffice?workbook=B.xlsx',chat=id=>'/applications/chat-console?thread='+id;
 let owner=a,effects=0,writes=0,delayed=null,records=mode==='read'?JSON.parse(fs.readFileSync(path,'utf8')):{};
 const doc={},adapter=(id,address,extra={})=>({bindingId:id,isCurrent:()=>true,isDirty:()=>false,authorize:()=>true,deliver:()=>{effects++;throw Error('unexpected effect')},dispose:()=>{},workspaceAddress:address,...extra});
 const c=create(catalog,{currentRoot:d=>d===doc,storage:()=>{throw Error('no handoff expected')}});
 const p=c.attachRoot('onlyoffice',doc,adapter('parent',()=>owner,{readEmbeddedAddress:(key,slot)=>records[key]?.[slot]??null,writeEmbeddedAddress:(key,slot,id,address,current)=>{assert(current());delayed=current;(records[key]??={})[slot]=address;writes++;fs.writeFileSync(path,JSON.stringify(records));return {status:'completed'}}}));
 if(mode==='write'){
   const one=p.admit('first','chat-console',adapter('one',()=>chat('one'))),two=p.admit('second','chat-console',adapter('two',()=>chat('two')));
   assert.equal(one.getAddress(),chat('one'));assert.equal(one.commitAddress(chat('new')).status,'completed');const guard=delayed;
   two.commitAddress(chat('two'));assert.equal(p.retainedAddress('first','chat-console'),chat('new'));assert.equal(p.getAddress(),a);
   assert.throws(()=>one.commitAddress(a));assert.throws(()=>p.retainedAddress('undeclared','chat-console'));
   one.release();assert(!guard());assert.throws(()=>one.commitAddress(chat('stale')));assert.equal(p.retainedAddress('first','chat-console'),chat('new'));
   two.release();owner=b;const three=p.admit('first','chat-console',adapter('three',()=>chat('three')));three.commitAddress(chat('three'));assert.equal(p.retainedAddress('second','chat-console'),null);const g=delayed;owner=a;assert(!g());assert.equal(writes,3);
 }else{
   assert.equal(p.retainedAddress('first','chat-console'),chat('new'));assert.equal(p.retainedAddress('second','chat-console'),chat('two'));
   const one=p.admit('first','chat-console',adapter('restored-one',()=>p.retainedAddress('first','chat-console'))),two=p.admit('second','chat-console',adapter('restored-two',()=>p.retainedAddress('second','chat-console')));
   assert.equal(one.getAddress(),chat('new'));assert.equal(two.getAddress(),chat('two'));assert.equal(writes,0);
 }
 assert.equal(effects,0);console.log('PASS '+mode);
}
