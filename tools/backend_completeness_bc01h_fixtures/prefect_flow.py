from prefect import flow,task
from pathlib import Path
@task(retries=1,retry_delay_seconds=1)
def first(nonce):
 p=Path('/data')/('retry-'+nonce)
 if not p.exists(): p.write_text('first'); raise RuntimeError('fixture transient failure')
 return 6
@task
def second(n): return n*7
@flow(name='bcfixture')
def fixture(nonce):
 val=second(first(nonce)); Path('/data/result-'+nonce).write_text(str(val)); return val
if __name__=='__main__': fixture.serve(name='worker',pause_on_shutdown=False)
