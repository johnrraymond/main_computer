"""Production Color/Chrome reconciliation must preserve paint without redundant work."""
from pathlib import Path
from playwright.sync_api import sync_playwright
from tools.mcel_phase2b_browser import launch_semantic_browser

SCRIPTS=Path(__file__).resolve().parents[1]/'main_computer/web/applications/scripts'


def test_color_treatments_keep_identity_and_rules_across_rebind_and_state_cycles():
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page()
            page.set_content('''<main id="root" data-mcel-region="region">
              <button id="a" role="tab" aria-selected="false">A</button>
              <button id="b" role="tab" aria-selected="false">B</button>
              <button id="other" data-mcel-color-state="prior" data-mcel-color-role="prior">Other</button>
            </main>''')
            for name in ('mcel-contract.js','mcel-law-registry.js','mcel-style-law.js',
                         'mcel-semantic-color-presentation.js'):
                page.add_script_tag(path=str(SCRIPTS/name))
            result=page.evaluate('''() => {
              const root=document.querySelector('#root'),a=root.querySelector('#a'),b=root.querySelector('#b'),other=root.querySelector('#other');
              const ir={schema:'mcel.application-ir.v1',surfaces:[{nodes:[],interfaceIntent:{regions:[{id:'region',purpose:'workspace'}]}}]};
              const mount=McelSemanticColorPresentation.mount({root,ir,inference:true,theme:'theme-machine'});
              const id=e=>e.getAttribute('data-mcel-color-state'),paint=e=>getComputedStyle(e).backgroundColor;
              const css=()=>document.querySelector('style[data-mcel-semantic-color-law]').textContent;
              const initial=[id(a),id(b),id(other)],rest=paint(a);
              const writes=[],native=Element.prototype.setAttribute;
              Element.prototype.setAttribute=function(name,value){if(name.startsWith('data-mcel-color-')||name==='data-mcel-semantic-color-full')writes.push({name,id:this.id,old:this.getAttribute(name),value:String(value)});return native.call(this,name,value);};
              try {
                a.setAttribute('aria-selected','true');mount.refresh();
                const selected=id(a),selectedPaint=paint(a),warm=css();
                a.setAttribute('aria-selected','false');mount.refresh();
                const restored=id(a)===initial[0]&&paint(a)===rest&&css()===warm;
                b.setAttribute('aria-selected','true');mount.refresh();
                const stable=[id(a)===initial[0],id(b)===selected,id(other)===initial[2],css()===warm,paint(b)===selectedPaint];
                root.prepend(other);mount.refresh({structureChanged:true});
                const reordered=id(other)===initial[2]&&css()===warm;
                const clone=a.cloneNode(true);clone.id='replacement';clone.removeAttribute('data-mcel-color-state');clone.removeAttribute('data-mcel-color-role');a.replaceWith(clone);mount.refresh({structureChanged:true});
                const rebound=id(clone)===initial[0]&&css()===warm&&!a.hasAttribute('data-mcel-color-state');
                const sameValueWrites=writes.filter(x=>x.old===x.value);
                const unrelatedWrites=writes.filter(x=>x.id==='other');
                const theme=mount.setTheme('theme-civic');const themeChanged=paint(clone)!==rest&&id(clone)===initial[0];
                mount.unmount();
                return {status:mount.status,selectedChanged:selected!==initial[0]&&selectedPaint!==rest,restored,stable,reordered,rebound,sameValueWrites,unrelatedWrites,theme:theme.status,themeChanged,cleanup:id(other)==='prior'&&other.getAttribute('data-mcel-color-role')==='prior'&&!clone.hasAttribute('data-mcel-color-state')&&!document.querySelector('style[data-mcel-semantic-color-law]')};
              }finally{Element.prototype.setAttribute=native;}
            }''')
            assert result['status']=='applied',result
            assert all(result[k] for k in ('selectedChanged','restored','reordered','rebound','themeChanged','cleanup')),result
            assert all(result['stable']) and result['theme']=='applied',result
            assert result['sameValueWrites']==[] and result['unrelatedWrites']==[],result
        finally:
            browser.close()


def test_tng_coalesces_mutations_and_cancels_pending_work_on_unapply():
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page()
            page.set_content('''<main id="root"><section data-mcel-region="workspace" data-mcel-purpose="workspace"><button id="command">Run</button></section></main>''')
            page.add_script_tag(path=str(SCRIPTS/'mcel-semantic-chrome-presentation-law.js'))
            result=page.evaluate('''async () => {
              const root=document.querySelector('#root'),region=root.querySelector('section'),command=root.querySelector('button');
              const law=McelSemanticChromePresentationLaw;let scans=0;
              const bridge={observeRuntimePresentationTargets:()=>{scans++;return {status:'source-bound',targets:[{kind:'region',element:region,role:'workspace'}]};}};
              const styleLaw={themePaletteFor:()=>Object.fromEntries(['primary','inset','glass','phosphor'].map(n=>['--mcel-theme-chrome-'+n,'#aabbcc']))};
              const applied=law.apply({root,ir:{application:{appId:'fixture'}},bridge,styleLaw,theme:'theme-machine',profile:'chrome-tng-side-rails'});
              const settle=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
              await settle();const before=scans;
              // These are ordinary relevant presentation mutations in separate microtasks.
              for(let i=0;i<8;i++){command.setAttribute('data-mcel-color-role','action.generic');await Promise.resolve();}
              await settle();const after=scans;
              const added=document.createElement('button');added.textContent='New';region.append(added);
              await settle();const material=added.getAttribute('data-mcel-chrome-material');
              const next=document.createElement('button');region.append(next);await Promise.resolve();
              const off=law.unapply(root),atClear=scans;await settle();
              return {applied:applied.status,scans:after-before,material,off:off.status,lateScans:scans-atClear,remaining:root.querySelectorAll('[data-mcel-chrome-material]').length};
            }''')
            assert result=={'applied':'applied','scans':1,'material':'raised-control','off':'unapplied','lateScans':0,'remaining':0},result
        finally:
            browser.close()
