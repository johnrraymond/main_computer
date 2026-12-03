import test from 'node:test'
import assert from 'node:assert/strict'
import {classifyUrl,endpoint} from './fa12_observer.mjs'
import {declineMetrics} from './metamask_onboarding.mjs'

test('URL categories cannot disclose tokens or address fragments',()=>{
  assert.equal(classifyUrl('chrome-extension://'+ 'a'.repeat(32)+'/notification.html#secret'),'metamask-notification')
  assert.equal(endpoint('https://dev.main-computer.localhost:8875/api/applications/worker/settings?token=secret'),'worker-settings')
  assert.equal(endpoint('https://testnet-hub.greatlibrary.io/api/hub/v1/requests/secret'),'hub-testnet')
})
function consentPage({heading=true,enabled=true,known=false}={}){
  let clicks=0
  const visible=(isVisible)=>({first(){return this},isVisible:async()=>isVisible,isEnabled:async()=>enabled,click:async()=>{clicks++}})
  return {url:()=>`chrome-extension://${'a'.repeat(32)}/home.html`,locator:s=>visible(known&&s.includes('metametrics-no-thanks')),getByText:r=>visible(heading&&r.test('Help improve MetaMask')),getByRole:(role,{name})=>visible(role==='button'&&name.test("No, don't send data")),clicks:()=>clicks}
}
test('new consent wording is explicitly opted out',async()=>{const p=consentPage();assert.equal(await declineMetrics(p),true);assert.equal(p.clicks(),1)})
test('generic decline without consent context never clicked',async()=>{const p=consentPage({heading:false});assert.equal(await declineMetrics(p),false);assert.equal(p.clicks(),0)})
test('disabled consent does not get force clicked',async()=>{const p=consentPage({enabled:false});assert.equal(await declineMetrics(p),false);assert.equal(p.clicks(),0)})
