from pathlib import Path
import pytest
from main_computer import gofer_service as g
from tools import mcel_email_gofer_migrate as t
from tools import mcel_email_gofer_sync_diagnostic as d
ROOT=Path(__file__).resolve().parents[1]

# Exact anchors from the pinned personal execution path, not UserIMAP.
SYNC='''type SyncOrchestrator struct {
}
func (o *SyncOrchestrator) startIDLEWatchers(ctx context.Context, accountID string) {
	if o.shouldUseOutlookGraphMail(cfg) {
		log.Printf("idle %s: skipping IMAP IDLE for Graph-first Outlook sync", accountID)
	}
}
func (o *SyncOrchestrator) runAccountWorker(ctx context.Context, accountID string, worker *accountWorker) {
	log.Printf("sync: account %s IDLE watchers started after baseline sync", accountID)
	<-ctx.Done()
}
'''
HANDLER='''func New() *Handler {
	if syncer != nil {
		syncer.SetMutationWake(h.signalMessageMutationWorker)
	}
}
'''

def fixture(tmp):
    mail=tmp/'internal/mail';mail.mkdir(parents=True)
    handler=tmp/'internal/handler';handler.mkdir(parents=True)
    (mail/'sync.go').write_text(SYNC);(handler/'handler.go').write_text(HANDLER)
    return mail,handler

def test_personal_hooks(tmp_path):
    mail,handler=fixture(tmp_path)
    t.patch_atomic_personal_receive(tmp_path,ROOT)
    sync=(mail/'sync.go').read_text(); h=(handler/'handler.go').read_text()
    assert 'if mcAtomicManagedConfig(cfg) { return }' in sync
    assert 'o.mcAtomicPersonalReceive(ctx, accountID)\n\t<-ctx.Done()' in sync
    assert 'syncer.SetMCAtomicPersonalHydrator(h.mcAtomicPersonalHydrate)' in h
    assert (mail/'mc_atomic_personal_receive.go').exists()
    assert (handler/'mc_atomic_personal_handler.go').exists()
    with pytest.raises(g.GoferError,match='CONTRACT_CHANGED'):t.patch_atomic_personal_receive(tmp_path,ROOT)

@pytest.mark.parametrize('broken',['worker','watcher','handler'])
def test_fail_closed(tmp_path,broken):
    mail,handler=fixture(tmp_path)
    path,old={'worker':(mail/'sync.go','<-ctx.Done()'),'watcher':(mail/'sync.go','shouldUseOutlookGraphMail'),'handler':(handler/'handler.go','SetMutationWake')}[broken]
    path.write_text(path.read_text().replace(old,'CHANGED'))
    with pytest.raises(g.GoferError,match='CONTRACT_CHANGED'):t.patch_atomic_personal_receive(tmp_path,ROOT)
    assert not (mail/'mc_atomic_personal_receive.go').exists()

def test_actual_policy_execution_report():
    result=d.summarize_logs('jmap atomic personal receive aa: policy=active poll_seconds=30\njmap atomic personal receive aa: cycle=sync-ok\njmap atomic hydration aa: attempted=0 persisted=0 deferred=0\njmap atomic personal receive bb: cycle=hydrator-unavailable',{'sender':'aa','recipient':'bb'})
    assert result['personal_receive_totals']=={'sender':{'active':1,'sync-ok':1},'recipient':{'hydrator-unavailable':1}}
    assert result['hydration_pass_totals']['sender']=={'attempted':0,'persisted':0,'deferred':0}
    assert result['related_lines']==0

def test_native_body_fetch_scoped_and_bounded():
    source=(ROOT/'docker/gofer-atomic/atomic_personal_handler.go').read_text()
    assert source.index('GetMessageStorageInfoForUser')<source.index('h.fetchAndStoreBody(')
    assert 'info.AccountID != accountID' in source
    assert 'message.AutoDownloadMaxBytes' in source
    assert 'message.ReadSavedMessage' in source
    worker=(ROOT/'docker/gofer-atomic/atomic_personal_receive.go').read_text()
    assert 'o.beginAccountSync(cycle, accountID, accountSyncBackground)' in worker
    assert worker.index('rows.Close()')<worker.index('if hydrate(attempt, accountID, id)')
    assert 'o.db.IsEmailSyncEnabled' in worker

def test_hydration_witness_requires_runtime_and_local_original():
    result={'recipient-local-inbox':{'cached_exact_in_folder':1,'cached_exact_in_search':1},'sync-logs':{}}
    assert d.hydration_witness(result)['status']=='INCOMPLETE'
    result['sync-logs']={'personal_receive_totals':{'recipient':{'sync-ok':1}},'hydration_pass_totals':{'recipient':{'persisted':1}}}
    assert d.hydration_witness(result)['status']=='VERIFIED'
    result['recipient-local-inbox']['cached_exact_in_folder']=0
    assert d.hydration_witness(result)['status']=='INCOMPLETE'


def test_formatting_and_log_changes(tmp_path):
    mail,handler=fixture(tmp_path)
    sync=mail/'sync.go'
    sync.write_text(SYNC.replace('skipping IMAP IDLE for Graph-first Outlook sync','different diagnostic wording').replace('\n\t<-ctx.Done()', '\n\n    <-ctx.Done()').replace('struct {','struct  {'))
    path=handler/'handler.go'
    path.write_text(HANDLER.replace('\t\tsyncer.SetMutationWake','        syncer.SetMutationWake'))
    t.patch_atomic_personal_receive(tmp_path,ROOT)
    assert '    o.mcAtomicPersonalReceive(ctx, accountID)\n    <-ctx.Done()' in sync.read_text()
    assert '        syncer.SetMCAtomicPersonalHydrator' in path.read_text()

def test_duplicate_worker_wait_refuses_without_writes(tmp_path):
    mail,handler=fixture(tmp_path)
    sync=mail/'sync.go'; path=handler/'handler.go'
    original=SYNC.replace('<-ctx.Done()', '<-ctx.Done()\n\t<-ctx.Done()')
    sync.write_text(original)
    with pytest.raises(g.GoferError,match='CONTRACT_CHANGED:worker-wait'):
        t.patch_atomic_personal_receive(tmp_path,ROOT)
    assert sync.read_text()==original and path.read_text()==HANDLER
    assert not (mail/'mc_atomic_personal_receive.go').exists()

def test_unrelated_wait_does_not_interfere(tmp_path):
    mail,_=fixture(tmp_path)
    sync=mail/'sync.go'
    sync.write_text(SYNC+'\nfunc unrelated() {\n\t<-ctx.Done()\n}\n')
    t.patch_atomic_personal_receive(tmp_path,ROOT)
    assert sync.read_text().count('o.mcAtomicPersonalReceive(ctx, accountID)')==1


def test_rfc_worker_hook_preserves_atomic_and_native_sync(tmp_path):
    mail,_=fixture(tmp_path)
    t.patch_atomic_personal_receive(tmp_path,ROOT)
    text=(mail/'sync.go').read_text()
    assert text.count('o.mcRFCPersonalReceive(ctx, accountID)')==1
    assert 'o.mcRFCPersonalReceive(ctx, accountID)\n\to.mcAtomicPersonalReceive(ctx, accountID)\n\t<-ctx.Done()' in text
    worker=(mail/'mc_atomic_personal_receive.go').read_text()
    rfc=worker.split('func (o *SyncOrchestrator) mcRFCPersonalReceive',1)[1].split('func (o *SyncOrchestrator) mcAtomicPersonalHydrate',1)[0]
    assert 'o.syncAccount' not in rfc and 'startIDLEWatchers' not in rfc
    assert 'mcPersonalHydrate(run, accountID, cursor, "imap rfc")' in rfc
    assert 'o.db.IsEmailSyncEnabled' in rfc and 'ctx.Done()' in rfc
    assert 'cfg.Provider == providers.ProviderIMAP && cfg.AuthMethod == "plain"' in worker
