"""Historical emitter witnesses are not current-runtime build authority."""
import copy
import pytest
from tools.python3_to_bend2 import b03v6_blocker_smoke as v6
from tools.python3_to_bend2 import b03v9_certify_and_build as v9

@pytest.fixture
def plans(tmp_path,monkeypatch):
    code,forced,_=v6.async_source(tmp_path)
    folder=tmp_path/'historical'
    old=v6.plan_files(folder,code,forced=forced)
    orig=v6.link.scalar_assets
    def current(code,worker):
        assets=orig(code,worker)
        if not worker:assets['native_scalar_effects.c']+=b'\n/* current runtime revision */\n'
        return assets
    monkeypatch.setattr(v6.link,'scalar_assets',current)
    new_folder=tmp_path/'current'
    new=v6.plan_files(new_folder,code,forced=forced)
    return code,folder,old,new_folder,new

def test_old_reference_only_current_strict_and_no_stale_root_oracle(plans):
    code,folder,old,new_folder,new=plans
    with pytest.raises(ValueError,match='bridge/runtime drift'):v6.verify_plan(folder,code,old)
    assert v6.verify_historical_emitter_plan(folder,code,old)
    assert v6.verify_plan(new_folder,code,new)
    expected={str(p['id']):'historical C hash' for p in old['parts']}
    matches=v9.matching_stock_c(old,new,expected)
    assert '0' not in matches and '1' in matches

@pytest.mark.parametrize('part_id,name',[(0,'native_scalar_effects.c'),(0,'b03v6_bridge.c'),(1,'native_scalar_effects.c')])
def test_retained_bytes_must_match_manifest(plans,part_id,name):
    code,folder,old,_,_=plans
    f=folder/f'part{part_id:03}'/name
    f.write_bytes(f.read_bytes()+b'\n/* corrupted */\n')
    with pytest.raises(ValueError,match='retained companion hash drift'):
        v6.verify_historical_emitter_plan(folder,code,old)

@pytest.mark.parametrize('part_id,name',[(0,'b03v6_bridge.c'),(1,'native_scalar_effects.c'),(0,'native_scalar_effects.js')])
def test_historical_exception_only_root_runtime(plans,part_id,name):
    code,folder,old,_,_=plans
    f=folder/f'part{part_id:03}'/name
    data=f.read_bytes()+b'\n/* modified and rehashed */\n';f.write_bytes(data)
    manifest=copy.deepcopy(old);manifest['parts'][part_id]['asset_sha256'][name]=v6.part.sha(data)
    with pytest.raises(ValueError,match='bridge/runtime drift'):
        v6.verify_historical_emitter_plan(folder,code,manifest)

def test_asset_inventory_not_relaxed(plans):
    code,folder,old,_,_=plans
    del old['parts'][0]['asset_sha256']['native_scalar_effects.c']
    with pytest.raises(ValueError,match='asset inventory drift'):
        v6.verify_historical_emitter_plan(folder,code,old)
