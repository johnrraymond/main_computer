import sys, pathlib
from dagster import asset, materialize, DagsterInstance, AssetKey
mode,nonce=sys.argv[1:]; p=pathlib.Path('/data'); instance=DagsterInstance.local_temp(str(p))
@asset
def source():
 if mode=='upstream_failure': raise RuntimeError('injected failure')
 return {'nonce':nonce,'n':6}
@asset
def derived(source):
 assert source['nonce']==nonce
 return source['n']*7
if mode in ('dependent_assets','rerun'):
 r=materialize([source,derived],instance=instance); assert r.success and r.output_for_node('derived')==42; (p/'run-id').write_text(r.run_id)
elif mode=='lineage':
 rid=(p/'run-id').read_text(); run=instance.get_run_by_id(rid); assert run.status.value=='SUCCESS'; events=instance.all_logs(rid); keys=[e.dagster_event.asset_key for e in events if e.dagster_event and e.dagster_event.event_type_value=='ASSET_MATERIALIZATION']; assert keys==[AssetKey('source'),AssetKey('derived')]; assert instance.get_latest_materialization_event(AssetKey('derived')).run_id==rid
elif mode=='upstream_failure':
 r=materialize([source,derived],instance=instance,raise_on_error=False); assert not r.success and not any(e.event_type_value=='ASSET_MATERIALIZATION' and e.asset_key==AssetKey('derived') for e in r.all_events)
else: raise ValueError(mode)
print('BC01D_PASS')
