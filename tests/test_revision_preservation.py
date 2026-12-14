import json
from collections import Counter
from main_computer.revision_service.advisory import advise
from main_computer.revision_service.advisory_cli import main
from main_computer.revision_service.preservation import classify
from main_computer.viewport_routes_revision_service import dispatch,ROOT
from test_revision_advisory import inventory
from test_revision_service_revctrl02b1 import setup,git,commit_fixture,enroll


def put(root,name,data='fixture\n'):
    path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(data)


def test_directory_ownership_and_shared_api(setup,capsys):
    s,a,b=setup;commit_fixture(a)
    for name in ('main_computer/revision_service/service.py','tests/test_old.py','nanojev/tools/old.py','nanojev/docker/old/Dockerfile'):
        put(a,name);git(a,'add','--',name)
    git(a,'commit','-m','project structure')
    put(a,'main_computer/revision_service/service.py','updated\n')
    paths={'main_computer/revision_service/advisory.py':'include_candidate','tests/test_new.py':'include_candidate','nanojev/docker/new/Dockerfile':'include_candidate','test_old.py':'shelf_candidate','patch.ps1':'shelf_candidate','main_computer2/test.py':'shelf_candidate','main_computer/revision_service/.env':'private_review','tests/trace.jsonl':'shelf_candidate'}
    for name in paths: put(a,name)
    for i in range(80): put(a,f'graphify-artifacts/run/a{i}.json');paths[f'graphify-artifacts/run/a{i}.json']='shelf_candidate'
    before=inventory(a)
    result=advise(a,git=s.git)
    assert {x['path']:x['classification'] for x in result['untracked']}==paths
    assert result['preservation_counts']==dict(Counter(paths.values()))
    bypath={x['path']:x for x in result['untracked']}
    assert 'matching_tracked_file_type' in bypath['main_computer/revision_service/advisory.py']['evidence']
    assert 'tracked_work_changed_in_same_directory' in bypath['main_computer/revision_service/advisory.py']['evidence']
    assert 'new_subtree_within_tracked_directory' in bypath['nanojev/docker/new/Dockerfile']['evidence']
    assert 'untracked_root_file' in bypath['patch.ps1']['evidence']
    assert 'entirely_untracked_top_level_tree' in bypath['main_computer2/test.py']['evidence']
    g=next(x for x in result['preservation_groups'] if x['directory']=='graphify-artifacts/')
    assert g['count']==80 and len(g['sample'])==3
    pid=enroll(s,a)['id'];code,response=dispatch(s,'GET',ROOT+f'/repositories/{pid}/advice','',None)
    assert code==200 and response['preservation_groups']==result['preservation_groups']
    assert main(['--source',str(a)],'inspect')==1
    out=capsys.readouterr().out
    assert 'LIKELY ADD: 3 files' in out and 'LIKELY SHELF: 84 files' in out and 'PRIVATE REVIEW: 1 files' in out
    assert '... 77 more' in out and len(out.splitlines())<60
    assert main(['--source',str(a),'--json'],'inspect')==1
    assert json.loads(capsys.readouterr().out)['untracked']==result['untracked']
    assert main(['--source',str(a),'--verbose'],'inspect')==1
    assert 'graphify-artifacts/run/a79.json' in capsys.readouterr().out
    assert inventory(a)==before


def test_no_root_ownership_inference_and_exact_prefix():
    paths=[b'root.py',b'app/new.py',b'application/new.py',b'app/sub/new.py']
    rows=[{'path':p.decode(),'path_hex':p.hex()} for p in paths]
    items,groups,counts=classify(rows,[b'root_old.py',b'app/old.py'])
    assert {r['path']:r['classification'] for r in items}=={'root.py':'shelf_candidate','app/new.py':'include_candidate','application/new.py':'shelf_candidate','app/sub/new.py':'include_candidate'}
    assert counts=={'include_candidate':2,'shelf_candidate':2}
