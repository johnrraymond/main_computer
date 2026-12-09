"""Controlled, opt-in TNG material ablation on the existing CE4 workload.
Only the disposable HTML fixture is modified. The normal CE4 gate is untouched.
All interventions start AFTER initial mount and directory expansion.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone
from uuid import uuid4

import pytest
import test_mcel_code_editor_tree_responsiveness as ce
from mcel_ce_tree_diagnostics import dump

ROOT=Path(__file__).resolve().parents[1]
PROFILE='chrome-tng-side-rails'
ARMS=('baseline','no-material-observer','no-crt-reinspection','no-border-inspection',
      'no-material-writes','no-material-feedback','no-flat-reinspection','no-redundant-color-writes')


def inject_material_probe(html,arm):
    def replace(old,new):
        nonlocal html
        if html.count(old)!=1:
            raise AssertionError(f'MATERIAL DIAG source anchor drift: expected one, observed {html.count(old)}: {old[:160]}')
        html=html.replace(old,new,1)
    # Operate on exact source anchors, not on global DOM/style prototypes.
    init='''<script>window.__ceMaterial={arm:ARM,active:false,observerBatches:0,observerRecords:0,eligibleBatches:0,skippedBatches:0,feedbackRecords:0,reconciles:0,reconcileMs:0,resolveMs:0,inheritPassMs:0,planMs:0,writeMs:0,crtCalls:0,crtMs:0,crtBypassed:0,flatChecks:0,flatCacheHits:0,flatMisses:0,flatBypassed:0,colorWrites:0,colorNoops:0,colorSkipped:0,flatRimReads:0,flatRimMs:0,crtRimReads:0,crtRimMs:0,rimBypassed:0,sheetWrites:0,markerWrites:0,markerRemovals:0,proposedWrites:0,assignments:0,inherited:0,batches:[],passes:[]};</script>'''.replace('ARM',json.dumps(arm))
    replace('<head>','<head>'+init)
    entry='const plainNavigationControl = element => {'
    replace(entry,entry+'\n      const probe=window.__ceMaterial;if(probe.active)probe.flatChecks++;')
    replace('if (flatCache.has(element)) return flatCache.get(element);',
            'if (flatCache.has(element)) {if(probe.active)probe.flatCacheHits++;return flatCache.get(element);}\n      if(probe.active){probe.flatMisses++;if(probe.arm==="no-flat-reinspection"){probe.flatBypassed++;return false;}}')
    replace('''const noRim = style && ['Top','Right','Bottom','Left'].every(side =>
        !parseFloat(style[`border${side}Width`]) ||
        ['none','hidden'].includes(style[`border${side}Style`]));''', '''const rimStart=performance.now();
      const skipRim=probe.active&&probe.arm==='no-border-inspection';
      const noRim = style && (skipRim || ['Top','Right','Bottom','Left'].every(side =>
        !parseFloat(style[`border${side}Width`]) ||
        ['none','hidden'].includes(style[`border${side}Style`])));
      if(probe.active){if(skipRim)probe.rimBypassed++;else{probe.flatRimReads++;probe.flatRimMs+=performance.now()-rimStart;}}''')
    entry='function inheritsEnclosingCRT(element, root, alreadyInherited=false) {'
    replace(entry,'''function inheritsEnclosingCRT(element, root, alreadyInherited=false) {
    const probe=window.__ceMaterial;if(!probe.active)return inheritsEnclosingCRTCore(element,root,alreadyInherited);
    probe.crtCalls++;
    // Preserve the last committed inheritance decision. This freezes the
    // classification, not just the return value of a particular CSS getter.
    if(probe.arm==='no-crt-reinspection'){probe.crtBypassed++;return alreadyInherited;}
    const start=performance.now();try{return inheritsEnclosingCRTCore(element,root,alreadyInherited);}finally{probe.crtMs+=performance.now()-start;}
  }
  function inheritsEnclosingCRTCore(element, root, alreadyInherited=false) {''')
    replace('''const framed=css=>['Top','Right','Bottom','Left'].some(side=>
      parseFloat(css[`border${side}Width`])>0 &&
      !['none','hidden'].includes(css[`border${side}Style`]));''','''const framed=css=>{
      const probe=window.__ceMaterial;
      if(probe.active&&probe.arm==='no-border-inspection'){probe.rimBypassed++;return false;}
      const start=performance.now();try{return ['Top','Right','Bottom','Left'].some(side=>
        parseFloat(css[`border${side}Width`])>0 &&
        !['none','hidden'].includes(css[`border${side}Style`]));}
      finally{if(probe.active){probe.crtRimReads++;probe.crtRimMs+=performance.now()-start;}}
    };''')
    # Color Law currently restamps every binding when its signature changes.
    # Suppress only idempotent attribute assignments, not actual color changes.
    replace("""element.setAttribute('data-mcel-color-state',id);
        element.setAttribute('data-mcel-color-role',role);""","""for(const [name,value] of [['data-mcel-color-state',id],['data-mcel-color-role',role]]){
          const probe=window.__ceMaterial;
          if(probe.active&&element.getAttribute(name)===value){
            probe.colorNoops++;if(probe.arm==='no-redundant-color-writes'){probe.colorSkipped++;continue;}
          }
          if(probe.active)probe.colorWrites++;element.setAttribute(name,value);
        }""")
    # Vulcan shares a few function names. Limit edits below to TNG's mount.
    prefix,sep,tail=html.partition('function mountMaterials({root, ir, bridge, rails},record) {')
    assert sep,'TNG material mount anchor missing'
    html,sep2,suffix=tail.partition('function mountStationaryGlass(root,record) {')
    assert sep2,'TNG material mount end anchor missing'
    replace("function reconcile(){return observeMaterialReconcile(root,'semantic-chrome-materials',reconcileCore);}",'''function reconcile(){
      const probe=window.__ceMaterial;
      if(!probe.active)return observeMaterialReconcile(root,'semantic-chrome-materials',reconcileCore);
      const start=performance.now();probe.reconciles++;
      const before={resolveMs:probe.resolveMs,inheritPassMs:probe.inheritPassMs,planMs:probe.planMs,writeMs:probe.writeMs,sheetWrites:probe.sheetWrites,markerWrites:probe.markerWrites,markerRemovals:probe.markerRemovals,crtCalls:probe.crtCalls,flatMisses:probe.flatMisses};
      try{return observeMaterialReconcile(root,'semantic-chrome-materials',reconcileCore);}finally{
        const elapsed=performance.now()-start;probe.reconcileMs+=elapsed;
        if(probe.passes.length<100)probe.passes.push({start,elapsed,...Object.fromEntries(Object.keys(before).map(k=>[k,probe[k]-before[k]]))});
      }
    }''')
    replace('''function reconcileCore() {
      const report = resolveMaterialTargets({root, ir, bridge, flatNavigationCache});''','''function reconcileCore() {
      const probe=window.__ceMaterial;let phase=performance.now();
      const report = resolveMaterialTargets({root, ir, bridge, flatNavigationCache});
      if(probe.active)probe.resolveMs+=performance.now()-phase;phase=performance.now();''')
    replace('''for (const element of nextInherited) report.assignments.delete(element);
      const win=root.ownerDocument.defaultView;''','''for (const element of nextInherited) report.assignments.delete(element);
      if(probe.active){probe.inheritPassMs+=performance.now()-phase;probe.assignments+=report.assignments.size;probe.inherited+=nextInherited.size;}
      phase=performance.now();
      const win=root.ownerDocument.defaultView;''')
    replace('''if (continuityText!==text) {
        continuitySheet.replaceSync(text);''','''if(probe.active)probe.planMs+=performance.now()-phase;phase=performance.now();
      // Dry-run computes the same plan but does not advance material ownership
      // or inheritance state. Count the writes that would have been made.
      if(probe.active&&probe.arm==='no-material-writes'){
        if(continuityText!==text)probe.proposedWrites++;
        for(const [element] of originalMarkers)if(!report.assignments.has(element)&&element.getAttribute(materialOwnerAttr)===profileId)probe.proposedWrites+=2;
        for(const [element,material] of report.assignments){if(element.getAttribute(materialOwnerAttr)!==profileId)probe.proposedWrites++;if(element.getAttribute(materialAttr)!==material)probe.proposedWrites++;}
        probe.writeMs+=performance.now()-phase;return;
      }
      if (continuityText!==text) {
        if(probe.active)probe.sheetWrites++;
        continuitySheet.replaceSync(text);''')
    replace('''if (original.material === null) element.removeAttribute(materialAttr);
            else element.setAttribute(materialAttr, original.material);
            if (original.owner === null) element.removeAttribute(materialOwnerAttr);
            else element.setAttribute(materialOwnerAttr, original.owner);''','''if(probe.active)probe.markerRemovals+=2;
            if (original.material === null) element.removeAttribute(materialAttr);
            else element.setAttribute(materialAttr, original.material);
            if (original.owner === null) element.removeAttribute(materialOwnerAttr);
            else element.setAttribute(materialOwnerAttr, original.owner);''')
    replace('''if (element.getAttribute(materialOwnerAttr) !== profileId)
          element.setAttribute(materialOwnerAttr, profileId);
        if(element.getAttribute(materialAttr)!==material)element.setAttribute(materialAttr,material);
      }
    }
    let observer;''','''if (element.getAttribute(materialOwnerAttr) !== profileId){
          if(probe.active)probe.markerWrites++;element.setAttribute(materialOwnerAttr, profileId);}
        if(element.getAttribute(materialAttr)!==material){if(probe.active)probe.markerWrites++;element.setAttribute(materialAttr,material);}
      }
      if(probe.active)probe.writeMs+=performance.now()-phase;
    }
    let observer;''')
    replace('''observer = new root.ownerDocument.defaultView.MutationObserver(records => {
      if (records.some(record=>relevantMutation(root,record) && (record.type==='childList' ||
          !['style','class'].includes(record.attributeName) ||
          record.target.hasAttribute('data-mcel-node') ||
          record.target.hasAttribute('data-mcel-region')))) reconcile();
    });''','''observer = new root.ownerDocument.defaultView.MutationObserver(records => {
      const probe=window.__ceMaterial;
      const eligible=record=>relevantMutation(root,record) && (record.type==='childList' ||
          !['style','class'].includes(record.attributeName) ||
          record.target.hasAttribute('data-mcel-node') ||
          record.target.hasAttribute('data-mcel-region'));
      if(!probe.active){if(records.some(eligible))reconcile();return;}
      probe.observerBatches++;probe.observerRecords+=records.length;
      const candidates=records.filter(eligible);
      const feedback=candidates.filter(r=>r.attributeName===materialAttr).length;probe.feedbackRecords+=feedback;
      const retained=probe.arm==='no-material-feedback'?candidates.filter(r=>r.attributeName!==materialAttr):candidates;
      const counts={};for(const r of candidates){const k=r.attributeName||r.type;counts[k]=(counts[k]||0)+1;}
      const skip=!retained.length||probe.arm==='no-material-observer';
      if(candidates.length)probe.eligibleBatches++;if(skip)probe.skippedBatches++;
      if(probe.batches.length<100)probe.batches.push({at:performance.now(),records:records.length,eligible:candidates.length,feedback,retained:retained.length,skip,causes:counts,targets:candidates.slice(0,5).map(r=>({attribute:r.attributeName,type:r.type,tag:r.target.localName,node:r.target.getAttribute?.('data-mcel-node'),region:r.target.getAttribute?.('data-mcel-region')}))});
      if(!skip)reconcile();
    });''')
    return prefix+sep+html+sep2+suffix


def child(arm,directory):
    assert arm in ARMS
    original=ce.fixture.scoped_html
    ce.fixture.scoped_html=lambda choice='Restore session':inject_material_probe(original(choice),arm)
    base=ce.ProbeTelemetry
    class MaterialTelemetry(base):
        def start(self):
            super().start()
            # Arm only after normal mount, expansion, and settled frames.
            self.page.evaluate('()=>{__ceMaterial.active=true;}')
        def finish(self,observed,failure=None):
            data=self.page.evaluate('()=>{__ceMaterial.active=false;return __ceMaterial;}')
            dump(directory/'material.json',data)
            super().finish(observed,failure)
            print('MATERIAL DIAG counters='+json.dumps({k:v for k,v in data.items() if k not in ('passes','batches')}),flush=True)
            print('MATERIAL DIAG passes='+json.dumps(data['passes']),flush=True)
            causes={}
            for batch in data['batches']:
                for key,value in batch['causes'].items():causes[key]=causes.get(key,0)+value
            print('MATERIAL DIAG mutation_causes='+json.dumps(causes),flush=True)
    ce.ProbeTelemetry=MaterialTelemetry
    try:
        ce.browser_probe(PROFILE,directory,False)
    except AssertionError:
        report=json.loads((directory/'summary.json').read_text(encoding='utf-8'))
        o=report.get('observed') or {}
        if not (o.get('same') and o.get('removed')==0 and o.get('rows')==502 and o.get('selected')=='src/b.js' and o.get('paths')==['','src'] and o.get('effects')==[] and o.get('chrome')==PROFILE and (max(o.get('timings',[0]))>=2500 or o.get('maxGap',0)>=1500)):
            raise
        print('MATERIAL DIAG original timing gate FAIL (diagnostic observation)',flush=True)
    assert (directory/'material.json').is_file(),'Material telemetry missing'


def verify_arm(arm,m):
    assert m['eligibleBatches']>0,(arm,'observer not exercised',m)
    if arm=='no-material-observer':
        assert m['reconciles']==0 and m['crtCalls']==0 and m['flatChecks']==0,(arm,m)
    else:
        assert m['reconciles']>0 or arm=='no-material-feedback',(arm,m)
    if arm=='no-crt-reinspection':
        assert m['crtCalls']>0 and m['crtBypassed']==m['crtCalls'] and m['crtMs']==0,(arm,m)
    if arm=='no-border-inspection':
        assert m['rimBypassed']>0 and m['flatRimReads']==m['crtRimReads']==0,(arm,m)
    if arm=='no-material-writes':
        assert m['sheetWrites']==m['markerWrites']==m['markerRemovals']==0,(arm,m)
    if arm=='no-material-feedback':
        assert all(b['retained']==b['eligible']-b['feedback'] for b in m['batches']),(arm,m)
    if arm=='no-flat-reinspection':
        assert m['flatMisses']>0 and m['flatBypassed']==m['flatMisses'] and m['flatRimReads']==0,(arm,m)
    if arm=='no-redundant-color-writes':
        assert m['colorSkipped']>0 and m['colorSkipped']==m['colorNoops'],(arm,m)


@pytest.mark.skipif(os.environ.get('MCEL_CE_MATERIAL_DIAGNOSTIC')!='1',reason='opt-in TNG material experiment')
def test_tng_material_reconciliation_comparison():
    root=ROOT/'runtime/reports/code-editor-tree-responsiveness/diagnostics'/('material-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid4().hex[:8]);root.mkdir(parents=True)
    print('MATERIAL DIAG artifacts='+str(root),flush=True)
    env=dict(os.environ);env['PYTHONPATH']=os.pathsep.join([str(ROOT),str(ROOT/'tests'),env.get('PYTHONPATH','')]);env['PYTHONIOENCODING']='utf-8'
    rows=[];errors=[]
    for arm in ARMS:
        directory=root/arm;directory.mkdir()
        cmd=[sys.executable,'-u',str(Path(__file__).resolve()),'--arm',arm,str(directory)]
        print('MATERIAL DIAG starting arm='+arm,flush=True)
        try:
            p=subprocess.run(cmd,cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
            stdout,stderr,code=p.stdout,p.stderr,p.returncode
        except subprocess.TimeoutExpired as e:
            def decode(v):return v.decode('utf-8',errors='replace') if isinstance(v,bytes) else v or ''
            stdout,stderr,code=decode(e.stdout),decode(e.stderr),None
        (directory/'stdout.log').write_text(stdout,encoding='utf-8');(directory/'stderr.log').write_text(stderr,encoding='utf-8')
        print(stdout,end='',flush=True);print(stderr,end='',flush=True)
        process={'arm':arm,'exit':code,'watchdog':code is None,'directory':str(directory)};dump(directory/'process.json',process)
        print('MATERIAL DIAG process='+json.dumps(process),flush=True)
        if code!=0:errors.append(process);continue
        try:
            d=json.loads((directory/'summary.json').read_text(encoding='utf-8'));m=json.loads((directory/'material.json').read_text(encoding='utf-8'));o=d['observed'];delta=d['metrics_delta']
            verify_arm(arm,m)
            assert delta.get('RecalcStyleDuration') is not None,(arm,'missing CDP metrics',d)
            row={'arm':arm,'maxOpenMs':round(max(o['timings']),2),'maxGapMs':round(o['maxGap'],2),'styleMs':delta['RecalcStyleDuration'],'recalcCount':delta.get('RecalcStyleCount'),'taskMs':delta.get('TaskDuration'),'scriptMs':delta.get('ScriptDuration'),'timingGate':'PASS' if max(o['timings'])<2500 and o['maxGap']<1500 else 'FAIL',**{k:round(v,2) if isinstance(v,float) else v for k,v in m.items() if k not in ('arm','active','passes','batches')}}
            rows.append(row);print('MATERIAL DIAG arm='+json.dumps(row),flush=True)
        except Exception as e:
            errors.append({**process,'error':repr(e)});print('MATERIAL DIAG verification error='+repr(e),flush=True)
    baseline=next((r for r in rows if r['arm']=='baseline'),None)
    if baseline:
        for row in rows:
            row['gapReductionPct']=round(100*(baseline['maxGapMs']-row['maxGapMs'])/max(1,baseline['maxGapMs']),2)
            row['styleReductionPct']=round(100*(baseline['styleMs']-row['styleMs'])/max(1,baseline['styleMs']),2)
    dump(root/'comparison.json',{'arms':rows,'errors':errors,'note':'Ablations alter rendering semantics in the disposable fixture only. Timing gate outcomes are observations, not certification. Phase timings are inclusive and overlap.'})
    print('MATERIAL DIAG comparison='+json.dumps(rows),flush=True)
    print('MATERIAL DIAG report='+str(root/'comparison.json'),flush=True)
    assert not errors,errors
    assert len(rows)==len(ARMS),(len(rows),len(ARMS))


if __name__=='__main__':
    assert sys.argv[1]=='--arm'
    child(sys.argv[2],Path(sys.argv[3]))
