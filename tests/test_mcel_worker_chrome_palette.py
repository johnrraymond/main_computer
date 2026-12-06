"""Native Worker wallet uses the shared palette; no compatibility markup fixture."""
from test_mcel_worker_wallet_compat import native_page, node
import pytest


@pytest.mark.parametrize('theme', ['theme-machine', 'theme-civic'])
def test_worker_wallet_palette_and_chrome_reversal(native_page, theme):
    page = native_page
    page.locator(node('wallet-add-email')+' input').fill('preserve@example.com')
    result = page.evaluate('''([theme,buttonSelector,inputSelector])=>{
      const root=document.getElementById('mcel-workbench');
      const app=window.__mcelWorker.app;
      const button=document.querySelector(buttonSelector),input=document.querySelector(inputSelector);
      const before=app.readState('state:wallet-guards');
      const law=McelSemanticChromePresentationLaw,styleLaw=McelLabStyleLaw;
      const bridge={observeRuntimePresentationTargets:()=>({status:'source-bound',targets:[...root.querySelectorAll('[data-mcel-region]')].map(element=>({element,kind:'region',role:element.dataset.mcelPurpose||'workspace'}))})};
      law.unapply(root);
      const palette=styleLaw.themePaletteFor(theme);
      app.setColorTheme(theme,palette);
      const apply=profile=>law.apply({root,ir:{application:{appId:'worker'}},bridge,theme,styleLaw,profile});
      const paint=()=>[getComputedStyle(button).color,getComputedStyle(button).backgroundColor,getComputedStyle(input).color,getComputedStyle(input).backgroundColor];
      const first=apply('chrome-vulcan').status,fresh=paint();
      const second=law.unapply(root).status;
      const third=apply('chrome-tng-side-rails').status,fourth=apply('chrome-vulcan').status,switched=paint();
      const fifth=law.unapply(root).status;
      return {statuses:[first,second,third,fourth,fifth],fresh,switched,preserved:button===document.querySelector(buttonSelector)&&input===document.querySelector(inputSelector)&&input.value==='preserve@example.com'&&JSON.stringify(before)===JSON.stringify(app.readState('state:wallet-guards'))};
    }''',[theme,node('wallet-connect')+' button',node('wallet-add-email')+' input'])
    assert all(s in ('applied','unapplied') for s in result['statuses']),result
    assert result['preserved'],result
    assert result['fresh']==result['switched'],result
