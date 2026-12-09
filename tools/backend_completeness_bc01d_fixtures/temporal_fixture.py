import asyncio,sys
from temporalio import workflow
from temporalio.client import Client
from temporalio.worker import Worker
@workflow.defn
class BCWorkflow:
    def __init__(self): self.value = None
    @workflow.run
    async def run(self, nonce: str) -> str:
        await workflow.wait_condition(lambda: self.value is not None)
        return nonce + ':' + self.value
    @workflow.signal
    async def finish(self, value: str): self.value = value
async def main():
    action,nonce=sys.argv[1:]; c=await Client.connect('temporal:7233'); ident='bc-'+nonce
    if action=='worker':
        # No arbitrary external dependencies or work on the client.
        async with Worker(c,task_queue='bc-queue',workflows=[BCWorkflow]): await asyncio.Future()
    elif action=='ready': await c.service_client.check_health()
    elif action=='start':
        # Start once, wait for the initial workflow task to complete before killing the worker.
        from temporalio.exceptions import WorkflowAlreadyStartedError
        try: h=await c.start_workflow(BCWorkflow.run,nonce,id=ident,task_queue='bc-queue')
        except WorkflowAlreadyStartedError: h=c.get_workflow_handle(ident)
        for _ in range(50):
            hist=await h.fetch_history()
            from temporalio.api.enums.v1 import EventType
            if any(e.event_type==EventType.EVENT_TYPE_WORKFLOW_TASK_COMPLETED for e in hist.events): break
            await asyncio.sleep(.2)
        else: raise AssertionError('workflow never executed')
    elif action=='signal': await c.get_workflow_handle(ident).signal(BCWorkflow.finish,'resume')
    elif action=='result': assert await asyncio.wait_for(c.get_workflow_handle(ident).result(),40)==nonce+':resume'
    print('BC01D_PASS')
if __name__=='__main__': asyncio.run(main())
