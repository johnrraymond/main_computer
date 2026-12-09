import sys,pathlib,time,datetime,os,json,urllib.request as u,urllib.error
os.environ['PREFECT_API_URL']='http://prefect:4200/api'
from prefect.client.orchestration import get_client
from prefect.states import Cancelled,Scheduled
import asyncio
from uuid import UUID
mode,nonce=sys.argv[1:]; p=pathlib.Path('/data/run-id')
async def work():
 async with get_client() as c:
  if mode=='ready': await c.hello(); return
  d=await c.read_deployment_by_name('bcfixture/worker')
  if mode=='register_deployment': assert d.id and d.name=='worker'
  elif mode=='api_submit':
   r=await c.create_flow_run_from_deployment(d.id,parameters={'nonce':nonce}); p.write_text(str(r.id))
  elif mode in ('remote_retry_result','independent_state'):
   rid=UUID(p.read_text()); deadline=time.monotonic()+105
   while True:
    r=await c.read_flow_run(rid)
    if r.state.is_final(): break
    assert time.monotonic()<deadline,'PREFECT_RUN_TIMEOUT'; await asyncio.sleep(1)
   assert r.state.is_completed() and (p.parent/('result-'+nonce)).read_text()=='42' and (p.parent/('retry-'+nonce)).exists()
   if mode=='remote_retry_result':
    from prefect.client.schemas.filters import TaskRunFilter,TaskRunFilterFlowRunId
    runs=await c.read_task_runs(task_run_filter=TaskRunFilter(flow_run_id=TaskRunFilterFlowRunId(any_=[rid]))); assert len(runs)>=2 and any(x.run_count>=2 for x in runs)
  elif mode=='cancel_pending':
   r=await c.create_flow_run_from_deployment(d.id,parameters={'nonce':nonce+'-cancel'},state=Scheduled(scheduled_time=datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=1))); await c.set_flow_run_state(r.id,Cancelled(),force=True); assert (await c.read_flow_run(r.id)).state.is_cancelled(); assert not (p.parent/('result-'+nonce+'-cancel')).exists()
  else: raise ValueError(mode)
asyncio.run(work()); print('BC01D_PASS')
