from pathlib import Path
import sqlite3
import re
import pytest
from main_computer import gofer_service as g
from tools import mcel_email_gofer_migrate as t
ROOT=Path(__file__).resolve().parents[1]

# Exact hook anchors from the pinned managed worker. The Docker build also
# compiles and tests the actual pinned native package before installation.
WORKER='''type UserIMAP struct {
\tbackgroundWake    chan struct{}
}
func (s *UserIMAP) sync(ctx context.Context, owner, id string, repair, background bool) error {
\t\treceiveErr = err
\t\tif err == nil {
\t\t\tinterval = s.pollIntervalFor(owner, id, interval)
\t\t}
}
const (
\tbodyRepairCalendar
)
if mode == bodyEnsure {
}
fetched = !force && db.IsBodyFetchedInternal(ctx, msgID)
\t\tvar raw []byte
\t\tif rawPath != "" && !force {
'''
WATCH='\tjmapAccount := scope.config.Provider == providers.ProviderJMAP\n'
DOCKER='RUN --mount=type=cache,target=/go/pkg/mod go test ./internal/mail/jmap -run "^TestMCAtomic" -count=1\n'

def fixture(tmp_path):
 d=tmp_path/'internal/mail'; d.mkdir(parents=True)
 (d/'user_imap.go').write_text(WORKER); (d/'user_imap_background.go').write_text(WATCH)
 (tmp_path/'Dockerfile').write_text(DOCKER); return d

def test_hooks(tmp_path):
 d=fixture(tmp_path); t.patch_atomic_receive(tmp_path,ROOT)
 text=(d/'user_imap.go').read_text()
 assert 'mcHydrate = background && err == nil && mcAtomicManagedConfig(scope.config)' in text
 assert 'defer func(){ if mcHydrate && ctx.Err()==nil { s.mcAtomicHydrate(ctx,owner,id) } }()' in text
 assert 'fetched = fetched && rawPath != ""' in text
 assert 'mode == bodyEnsure || mode == bodyEnsureOriginal' in text
 assert 'mcAtomicReceivePoll(scope.config, interval)' in text
 assert 's.stopWatchesLocked(scope.id)' in (d/'user_imap_background.go').read_text()
 assert 'go test ./internal/mail -run "^TestMCAtomicReceive"' in (tmp_path/'Dockerfile').read_text()
 assert (d/'mc_atomic_receive.go').exists()
 with pytest.raises(g.GoferError,match='CONTRACT_CHANGED'): t.patch_atomic_receive(tmp_path,ROOT)

def test_missing_anchor_fails_closed(tmp_path):
 d=fixture(tmp_path); (d/'user_imap.go').write_text(WORKER.replace('receiveErr = err','receiveErr = other'))
 with pytest.raises(g.GoferError,match='CONTRACT_CHANGED'): t.patch_atomic_receive(tmp_path,ROOT)
 assert not (d/'mc_atomic_receive.go').exists()

def test_candidate_query_scoped_and_rotates():
 text=(ROOT/'docker/gofer-atomic/atomic_receive.go').read_text()
 sql=re.search(r'const mcAtomicMissingOriginalsSQL = `([^`]+)`',text)[1]
 db=sqlite3.connect(':memory:'); db.execute('CREATE TABLE messages (id INTEGER PRIMARY KEY, account_id TEXT, raw_path TEXT)')
 db.executemany('INSERT INTO messages VALUES (?,?,?)',[(1,'a',''),(2,'a',None),(3,'a','cached'),(4,'b',''),(5,'a','')])
 ids=lambda cursor:[r[0] for r in db.execute(sql,('a',cursor,cursor,2))]
 assert ids(0)==[5,2]; assert ids(2)==[1]; assert ids(1)==[]

@pytest.mark.parametrize('present',[True,False])
def test_install_label(tmp_path,monkeypatch,present):
 labels={'com.main-computer.gofer.base':g.IMAGE,t.ATOMIC_BLOB_LABEL:t.ATOMIC_BLOB_VERSION,t.ATOMIC_IDENTITY_LABEL:t.ATOMIC_IDENTITY_VERSION,t.ATOMIC_UPLOAD_LABEL:t.ATOMIC_UPLOAD_VERSION,t.ATOMIC_SEND_LABEL:t.ATOMIC_SEND_VERSION}
 if present: labels[t.ATOMIC_RECEIVE_LABEL]=t.ATOMIC_RECEIVE_VERSION
 monkeypatch.setattr(g,'installation',lambda root:'fixture')
 monkeypatch.setattr(t,'inspect_image',lambda *a,**k:{'Id':'sha256:'+'b'*64,'Config':{'Labels':labels}})
 calls=[]; monkeypatch.setattr(t,'activate',lambda *a,**k:calls.append(a))
 assert t.main(['install','--root',str(tmp_path),'--authorize-gofer-replacement','--authorize-post-cutover-upgrade'])==(0 if present else 2)
 assert bool(calls)==present
