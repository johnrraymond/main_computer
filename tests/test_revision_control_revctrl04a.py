"""Independent geometry and source contract gates for REVCTRL-04A.
The real-origin browser regression remains mandatory in REVCTRL-04 acceptance.
"""
from pathlib import Path
import subprocess
import shutil
import json
import pytest

ROOT=Path(__file__).resolve().parents[1]
SCRIPTS=ROOT/'main_computer/web/applications/scripts'


def test_stationary_glass_excludes_union_and_bounds():
    node=shutil.which('node')
    assert node, 'Node.js is required by the paired-source compiler and this geometry witness'
    source=(SCRIPTS/'mcel-semantic-chrome-presentation-law.js').read_text(encoding='utf-8')
    start=source.index('  function stationaryGlassClip(');end=source.index('  function mountStationaryGlass(',start)
    geometry=source[start:end]
    # Evaluate the actual compositor polygon using an independent ray-crossing
    # test. Overlapping exclusions must never cancel each other and expose glass.
    witness=r'''
const assert=require('node:assert/strict');
function covered(clip,x,y){
  if(clip===null)return false;
  if(clip==='none')return true;
  const pts=[...clip.matchAll(/(-?[\d.]+)px (-?[\d.]+)px/g)].map(m=>[Number(m[1]),Number(m[2])]);
  let odd=false;for(let i=0,j=pts.length-1;i<pts.length;j=i++){
    const [xi,yi]=pts[i],[xj,yj]=pts[j];
    if((yi>y)!==(yj>y)&&x<(xj-xi)*(y-yi)/(yj-yi)+xi)odd=!odd;
  }return odd;
}
const input=[{l:10,t:10,r:60,b:60},{l:40,t:40,r:90,b:90},{l:15,t:15,r:20,b:20},{l:-10,t:70,r:20,b:110}];
const clip=stationaryGlassClip(100,100,input);assert(clip.includes('evenodd'));
let checked=0;for(let x=.5;x<100;x++)for(let y=.5;y<100;y++){
  const expected=!input.some(r=>x>=r.l&&x<r.r&&y>=r.t&&y<r.b);
  assert.equal(covered(clip,x,y),expected,JSON.stringify({x,y,expected,clip}));checked++;
}
assert.equal(stationaryGlassClip(100,100,[]),'none');
assert.equal(stationaryGlassClip(100,100,Array(65).fill(input[0])),null);
assert.equal(covered(stationaryGlassClip(100,100,[{l:0,t:0,r:100,b:100}]),50.5,50.5),false);
console.log(JSON.stringify({checked,overlap:'PASS',nested:'PASS',clipped:'PASS',budget:'PASS'}));
'''
    proc=subprocess.run([node,'-'],input=geometry+witness,text=True,capture_output=True,timeout=15)
    assert proc.returncode==0, {'exit_status':proc.returncode,'stdout':proc.stdout,'stderr':proc.stderr}
    assert json.loads(proc.stdout)['checked']==10000


def test_view_receiver_installed_independently_of_control_presentation():
    source=(SCRIPTS/'mcel-semantic-operational-runtime.js').read_text(encoding='utf-8')
    render=source[source.index('    function renderNode(n)'):source.index('    function installAddressableViewReceiver(tree)')]
    receiver=source[source.index('    function installAddressableViewReceiver(tree)'):source.index('    // A document workbench',source.index('    function installAddressableViewReceiver(tree)'))]
    assert 'binding.navigate=(value,apply)' not in render
    assert 'binding.navigate=(value,apply)' in receiver
    assert 'addressable-view-control-missing-or-duplicate' in receiver
    assert 'const tree=renderRegion(c.rootId);\n    installAddressableViewReceiver(tree);' in receiver
    assert 'viewRegistration.requestNavigation({' in receiver and 'global.history.pushState' in receiver
    assert 'if (addressable || (expert && params[0].schema.enum.length <= 6))' in render
