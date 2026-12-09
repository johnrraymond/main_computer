"""Opt-in TNG mouse lifecycle experiment. Production sources and CE4 gate unchanged."""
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
ARMS=('baseline','no-hologram','retain-hologram','no-pointer')


def inject_mouse_probe(html,arm):
    def replace(old,new):
        nonlocal html
        if html.count(old)!=1:
            raise AssertionError(f'MOUSE DIAG source anchor drift: expected one, observed {html.count(old)}: {old[:140]}')
        html=html.replace(old,new,1)
    init='''<script>window.__ceMouse={arm:ARM,mouseMounts:0,mouseBuilds:0,mouseRemovals:0,mouseReuses:0,mouseMountMs:0,illuminateCalls:0,darkenCalls:0,atlasWrites:0,transformWrites:0,pointerMounts:0,pointerMountMs:0,pointerPaints:0,pointerObserverBatches:0,glitterMounts:0,glitterPrepareCalls:0,glitterBuilds:0,opticsMounts:0};</script>'''.replace('ARM',json.dumps(arm))
    replace('<head>','<head>'+init)
    entry='function mountHolographicMouse(root,record) {'
    replace(entry,entry+'''\n    const probe=window.__ceMouse,mouseStarted=performance.now();probe.mouseMounts++;
    if(probe.arm==='no-hologram')return {illuminate(){},darken(){}};
''')
    replace("const surface=doc.createElement('div');\n    surface.setAttribute('data-mcel-tng-holographic-mouse-surface','');",'''const retained=probe.arm==='retain-hologram'&&window.__ceRetainedMouse?.isConnected?window.__ceRetainedMouse:null;
    const surface=retained||doc.createElement('div');
    if(retained)probe.mouseReuses++;else probe.mouseBuilds++;
    if(probe.arm==='retain-hologram')window.__ceRetainedMouse=surface;
    surface.setAttribute('data-mcel-tng-holographic-mouse-surface','');''')
    replace('record.defer(()=>surface.remove());doc.body.appendChild(surface);\n    let lastAngle', '''record.defer(()=>{if(probe.arm==='retain-hologram'){surface.style.display='none';}else{probe.mouseRemovals++;surface.remove();}});
    if(!surface.isConnected)doc.body.appendChild(surface);
    probe.mouseMountMs+=performance.now()-mouseStarted;
    let lastAngle''')
    replace("function darken(){\n      if(visible){surface.style.display='none';visible=false;}","function darken(){\n      probe.darkenCalls++;\n      if(visible){surface.style.display='none';visible=false;}")
    replace('function illuminate(hit,x,y){','function illuminate(hit,x,y){\n      probe.illuminateCalls++;')
    replace('if(angle!==lastAngle){','if(angle!==lastAngle){\n        probe.atlasWrites++;')
    replace('if(position!==lastPosition){surface.style.transform=position;','if(position!==lastPosition){probe.transformWrites++;surface.style.transform=position;')
    entry='function mountPointerGlow(root,record) {'
    replace(entry,entry+'''\n    const pointerProbe=window.__ceMouse,pointerStarted=performance.now();pointerProbe.pointerMounts++;
    if(pointerProbe.arm==='no-pointer')return {setOilGlitter(){return null;}};
''')
    replace('function paint(){\n      frame=0;', 'function paint(){\n      pointerProbe.pointerPaints++;\n      frame=0;')
    replace('if(!records.some(record=>relevantMutation(root,record)))return;\n      if(!bufferAcquiring(root))glitter.darken();','pointerProbe.pointerObserverBatches++;\n      if(!records.some(record=>relevantMutation(root,record)))return;\n      if(!bufferAcquiring(root))glitter.darken();')
    replace('return {setOilGlitter:options=>glitter.set(options)};', 'pointerProbe.pointerMountMs+=performance.now()-pointerStarted;\n    return {setOilGlitter:options=>glitter.set(options)};')
    for name,key in [('mountGlassOptics','opticsMounts'),('mountLocalizedGlitter','glitterMounts')]:
        entry=f'function {name}(root,record) {{'
        replace(entry,entry+f'\n    window.__ceMouse.{key}++;')
    replace('function prepare(){\n      if(surfaces.length)return;', 'function prepare(){\n      window.__ceMouse.glitterPrepareCalls++;\n      if(surfaces.length)return;\n      window.__ceMouse.glitterBuilds++;')
    return html


def child(arm,directory):
    assert arm in ARMS
    original=ce.fixture.scoped_html
    ce.fixture.scoped_html=lambda choice='Restore session':inject_mouse_probe(original(choice),arm)
    base=ce.ProbeTelemetry
    class MouseTelemetry(base):
        def start(self):
            self.mouse_before=self.page.evaluate('()=>({...__ceMouse})')
            super().start()
        def finish(self,observed,failure=None):
            super().finish(observed,failure)
            after=self.page.evaluate('()=>({...__ceMouse})')
            snapshot=self.page.evaluate('''()=>({mouse:document.querySelectorAll('[data-mcel-tng-holographic-mouse-surface]').length,glow:document.querySelectorAll('[data-mcel-tng-pointer-glow]').length,glitter:document.querySelectorAll('[data-mcel-tng-localized-glitter]').length})''')
            delta={k:round(v-self.mouse_before[k],3) for k,v in after.items() if isinstance(v,(int,float))}
            data={'arm':arm,'beforeSwitches':self.mouse_before,'afterSwitches':after,'duringSwitches':delta,'liveSurfaces':snapshot}
            dump(directory/'mouse.json',data)
            print('MOUSE DIAG lifecycle='+json.dumps(data),flush=True)
    ce.ProbeTelemetry=MouseTelemetry
    try:
        ce.browser_probe(PROFILE,directory,False)
    except AssertionError:
        # Timing failures are observations; structural failures remain failures.
        report=json.loads((directory/'summary.json').read_text(encoding='utf-8'))
        o=report.get('observed') or {}
        if not (o.get('same') and o.get('removed')==0 and o.get('rows')==502 and o.get('selected')=='src/b.js' and o.get('paths')==['','src'] and o.get('effects')==[] and o.get('chrome')==PROFILE and (max(o.get('timings',[0]))>=2500 or o.get('maxGap',0)>=1500)):
            raise
        print('MOUSE DIAG original timing gate FAIL (diagnostic observation)',flush=True)
    assert (directory/'mouse.json').is_file(),'Mouse lifecycle telemetry missing'


@pytest.mark.skipif(os.environ.get('MCEL_CE_MOUSE_DIAGNOSTIC')!='1',reason='opt-in controlled TNG mouse experiment')
def test_tng_mouse_lifecycle_comparison():
    root=ROOT/'runtime/reports/code-editor-tree-responsiveness/diagnostics'/('mouse-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid4().hex[:8])
    root.mkdir(parents=True)
    print('MOUSE DIAG artifacts='+str(root),flush=True)
    env=dict(os.environ);env['PYTHONPATH']=os.pathsep.join([str(ROOT),str(ROOT/'tests'),env.get('PYTHONPATH','')]);env['PYTHONIOENCODING']='utf-8'
    rows=[];errors=[]
    for arm in ARMS:
        directory=root/arm;directory.mkdir()
        cmd=[sys.executable,'-u',str(Path(__file__).resolve()),'--arm',arm,str(directory)]
        try:
            p=subprocess.run(cmd,cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
            stdout,stderr,code=p.stdout,p.stderr,p.returncode
        except subprocess.TimeoutExpired as e:
            def decode(v):return v.decode('utf-8',errors='replace') if isinstance(v,bytes) else v or ''
            stdout,stderr,code=decode(e.stdout),decode(e.stderr),None
        (directory/'stdout.log').write_text(stdout,encoding='utf-8');(directory/'stderr.log').write_text(stderr,encoding='utf-8')
        print(stdout,end='',flush=True);print(stderr,end='',flush=True)
        if code!=0:
            errors.append({'arm':arm,'exit':code,'watchdog':code is None,'directory':str(directory)});continue
        d=json.loads((directory/'summary.json').read_text(encoding='utf-8'));m=json.loads((directory/'mouse.json').read_text(encoding='utf-8'));o=d['observed'];delta=d['metrics_delta'];during=m['duringSwitches'];after=m['afterSwitches']
        row={'arm':arm,'maxOpenMs':round(max(o['timings']),2),'maxGapMs':round(o['maxGap'],2),'styleMs':delta.get('RecalcStyleDuration'),'taskMs':delta.get('TaskDuration'),'scriptMs':delta.get('ScriptDuration'),'timingGate':'PASS' if max(o['timings'])<2500 and o['maxGap']<1500 else 'FAIL','mountsDuring':during['mouseMounts'],'buildsDuring':during['mouseBuilds'],'removalsDuring':during['mouseRemovals'],'reusesDuring':during['mouseReuses'],'atlasWritesDuring':during['atlasWrites'],'illuminatesDuring':during['illuminateCalls'],'pointerPaintsDuring':during['pointerPaints'],'pointerObserverBatchesDuring':during['pointerObserverBatches'],'glitterBuildsDuring':during['glitterBuilds'],'totalMouseBuilds':after['mouseBuilds'],'totalPointerMounts':after['pointerMounts'],'totalMouseMountMs':after['mouseMountMs'],'liveSurfaces':m['liveSurfaces']}
        rows.append(row);print('MOUSE DIAG arm='+json.dumps(row),flush=True)
        expected={'baseline':(1,1,1),'no-hologram':(0,1,1),'retain-hologram':(1,1,1),'no-pointer':(0,0,0)}[arm]
        actual=tuple(m['liveSurfaces'][k] for k in ('mouse','glow','glitter'))
        if actual!=expected or row['styleMs'] is None:errors.append({'arm':arm,'expectedLiveSurfaces':expected,'actual':actual,'styleMs':row['styleMs']})
    dump(root/'comparison.json',{'arms':rows,'errors':errors,'note':'Diagnostic only. Original acceptance test remains separate and unchanged.'})
    print('MOUSE DIAG comparison='+json.dumps(rows),flush=True)
    print('MOUSE DIAG report='+str(root/'comparison.json'),flush=True)
    assert not errors,errors


if __name__=='__main__':
    assert sys.argv[1]=='--arm'
    child(sys.argv[2],Path(sys.argv[3]))
