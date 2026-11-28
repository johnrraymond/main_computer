// Exercise real application script with a minimal DOM/event/fetch contract.
// Not a browser rendering test.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(process.argv[2],'utf8'), script=fs.readFileSync(process.argv[3],'utf8');
class Element {
  constructor(){this.children=[];this.dataset={};this.attrs={};this.events={};this.hidden=false;this.value='';this.textContent='';}
  addEventListener(name,fn){this.events[name]=fn;}
  setAttribute(k,v){this.attrs[k]=v;}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=nodes;}
  focus(){} reset(){} getClientRects(){return [1];}
  click(){return this.events.click?.({preventDefault(){}});}
}
const nodes={}; for(const match of html.matchAll(/<[^>]+\bid="mc-mail-([^\"]+)"[^>]*>/g)){const e=new Element();e.hidden=/\bhidden\b/.test(match[0]);nodes[match[1]]=e;}
const root=new Element(); root.querySelector=id=>nodes[id.replace('#mc-mail-','')];
const providers=['gmail','outlook','yahoo','other'].map(provider=>Object.assign(new Element(),{dataset:{mailProvider:provider}}));
root.querySelectorAll=sel=>sel==='[data-mail-provider]'?providers:[];
const doc={getElementById:()=>root,createElement:()=>new Element(),addEventListener(){},hidden:false};
const win={addEventListener(){}};let senders={},failed=false;const requests=[];
const fetch=async(_,opts)=>{const p=JSON.parse(opts.body);requests.push(p);if(failed)return {ok:false,json:async()=>({ok:false,error:'GOFER_NOT_RUNNING'})};return {ok:true,json:async()=>({ok:true,senders,messages:[],total:0,available:0,page_size:20})};};
const ctx=vm.createContext({document:doc,window:win,fetch,setTimeout:()=>1,console});vm.runInContext(script,ctx);
const tick=()=>new Promise(resolve=>setImmediate(resolve));const init=async()=>{vm.runInContext('initEmailApp()',ctx);await tick();await tick();};
const all=e=>[e,...e.children.flatMap(all)];const named=()=>all(nodes.accounts).filter(n=>n.className==='email-account-name');
(async()=>{
  failed=true;await init();assert.equal(nodes.add.hidden,true);assert.equal(nodes.enrollment.hidden,true);
  failed=false;await init();assert.equal(nodes.add.hidden,false);assert.equal(nodes.add.attrs['aria-pressed'],'true');assert.equal(nodes.accounts.children.length,0);assert.equal(nodes.enrollment.hidden,false);assert.equal(nodes.compose.hidden,true);assert.equal(requests.filter(x=>x.action==='list').length,0);
  senders={a:{email:'alpha@example.test'}};await init();assert.equal(named().length,1);assert.equal(nodes.enrollment.hidden,true);assert.equal(nodes.compose.hidden,false);assert.equal(requests.at(-1).account,'a');assert.equal(nodes.accounts.children.some(n=>n.className==='email-unified'),false);
  senders={...senders,b:{email:'beta@example.test'}};await init();assert.equal(named().length,2);assert.equal(nodes.accounts.children[0].textContent,'Unified Inbox');
  named().find(n=>n.dataset.mailAccount==='b').click();await tick();assert.equal(requests.at(-1).account,'b');
  all(nodes.accounts).find(n=>n.dataset.mailFolder==='sent'&&n.dataset.mailAccount==='b').click();await tick();assert.equal(requests.at(-1).folder,'sent');assert.equal(requests.at(-1).account,'b');
  nodes.add.click();assert.equal(nodes.enrollment.hidden,false);assert.equal(nodes.compose.hidden,true);
  providers[1].click();assert.match(nodes['enroll-status'].textContent,/OAuth enrollment is not yet enabled/);assert.equal(nodes['enroll-form'].hidden,true);
  providers[2].click();assert.equal(nodes['enroll-form'].hidden,false);assert.equal(nodes['enroll-servers'].hidden,true);
  nodes.accounts.children[0].click();await tick();assert.equal(requests.at(-1).account,'');assert.equal(requests.at(-1).folder,'inbox');
  senders={b:{email:'beta@example.test'}};await init();assert.equal(named().length,1);assert.equal(requests.at(-1).account,'b');assert.equal(nodes.accounts.children.some(n=>n.className==='email-unified'),false);
  senders={};await init();assert.equal(nodes.accounts.children.length,0);assert.equal(nodes.enrollment.hidden,false);assert.equal(nodes.add.attrs['aria-pressed'],'true');assert.equal(nodes.compose.hidden,true);assert.equal(nodes.pager.hidden,true);
  console.log('EMAIL_ACCOUNT_NAVIGATION PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});
