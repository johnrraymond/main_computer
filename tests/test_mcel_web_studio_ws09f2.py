"""WS09F2: bounded production website restore on a large real Git checkout."""
import subprocess

from main_computer.revision_service.service import Git
from main_computer.revision_service.selected import MAX_INDEX
from test_mcel_web_studio_ws09e1 import production, prepare, witness
from test_mcel_web_studio_ws07 import websites, refuse
from test_revision_service_revctrl02b1 import setup, git


def test_large_installation_inventory_restoration(production):
    s,a,b,p,q,body,baseline=production
    # Reuse one real blob across many unrelated indexed paths. No working-tree
    # creation or Git hooks are needed for this disposable repository fixture.
    oid=git(a,'rev-parse','HEAD:old.txt').strip()
    paths=[f'unrelated/{i:05d}-'+('x'*100)+'.txt' for i in range(6000)]
    records=b''.join(b'100644 '+oid+b'\t'+path.encode()+b'\n' for path in paths)
    subprocess.run(['git','-C',str(a),'update-index','--index-info'],input=records,check=True)
    git(a,'commit','-m','large unrelated inventory')
    for args in [('ls-files','-v','-z'),('ls-files','--stage','-z'),('ls-tree','-r','-z','HEAD')]:
        assert Git.LIMIT < len(git(a,*args)) < MAX_INDEX
    assert (a/'.git/index').stat().st_size < MAX_INDEX
    refuse('OBSERVATION_TOO_LARGE',lambda:s.git.run(a,'ls-files','-v','-z'))
    # Existing global special-index refusal must remain effective even for an
    # unrelated file in a large installation.
    git(a,'update-index','--skip-worktree','--',paths[0])
    refuse('UNSUPPORTED_INDEX',lambda:prepare(s,body))
    git(a,'update-index','--no-skip-worktree','--',paths[0])
    plan=prepare(s,body)
    witness(s,a,body,baseline,plan)
