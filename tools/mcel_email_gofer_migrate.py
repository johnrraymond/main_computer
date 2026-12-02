"""Explicit, non-destructive Atomic Mail -> native Gofer migration."""
from __future__ import annotations
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from main_computer import gofer_service as g, mcel_email_public_accounts as public
from main_computer import mcel_email_gofer_atomic as migration
from main_computer.auth_bootstrap import _replace_private

UPSTREAM='https://github.com/cristianadrielbraun/gofer.git'
SDK='@atomicmail/agent-skill'
LOCAL_SOURCE_LABEL='com.main-computer.gofer.local-source'
LOCAL_SOURCE_VERSION='2'
ATOMIC_BLOB_LABEL='com.main-computer.gofer.atomic-blob'
ATOMIC_BLOB_VERSION='1'
ATOMIC_IDENTITY_LABEL='com.main-computer.gofer.atomic-identity'
ATOMIC_IDENTITY_VERSION='1'
ATOMIC_UPLOAD_LABEL='com.main-computer.gofer.atomic-upload'
ATOMIC_UPLOAD_VERSION='1'
ATOMIC_SEND_LABEL='com.main-computer.gofer.atomic-structured-send'
ATOMIC_SEND_VERSION='2'
ATOMIC_RECEIVE_LABEL='com.main-computer.gofer.atomic-receive'
ATOMIC_RECEIVE_VERSION='2'
RFC_RECEIVE_LABEL='com.main-computer.gofer.rfc-receive'
RFC_RECEIVE_VERSION='1'


def command(args, cwd=None, timeout=1800):
    p=subprocess.run(args,cwd=cwd,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=timeout)
    if p.returncode: raise g.GoferError('GOFER_ATOMIC_BUILD_COMMAND_FAILED')
    return p.stdout.strip()


def patch_source(source, root, sdk_version):
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?',sdk_version):
        raise g.GoferError('GOFER_ATOMIC_SDK_VERSION_INVALID')
    path=source/'internal/mail/jmap/session.go'
    text=path.read_text(encoding='utf-8')
    for pattern,value in ((r'(func BasicAuth\(username, password string\) Auth \{)', 'password'),(r'(func BearerAuth\(token string\) Auth \{)', 'token')):
        text,n=re.subn(pattern,lambda m:m[0]+'\n\tif auth, ok := mcAtomicAuth('+value+'); ok { return auth }',text)
        if n!=1: raise g.GoferError('GOFER_ATOMIC_UPSTREAM_AUTH_CONTRACT_CHANGED')
    path.write_text(text,encoding='utf-8')
    for filename in ('atomic_auth.go','atomic_auth_test.go'):
        shutil.copyfile(root/'docker/gofer-atomic'/filename,path.parent/('mc_'+filename))
    dockerfile=source/'Dockerfile'; text=dockerfile.read_text(encoding='utf-8')
    hook='RUN apk add --no-cache nodejs npm && npm install --global --prefix /usr/local --no-audit --no-fund '+SDK+'@'+sdk_version+' && test -x /usr/local/bin/atomicmail\nUSER gofer'
    text,n=re.subn(r'(?m)^USER gofer\s*$',lambda _:hook,text)
    if n!=1: raise g.GoferError('GOFER_ATOMIC_UPSTREAM_DOCKER_CONTRACT_CHANGED')
    dockerfile.write_text(text+'\n',encoding='utf-8')


def patch_atomic_blob(source, root):
    """Hook the pinned native downloader, not its callers or storage layer."""
    path=source/'internal/mail/jmap/blob.go'
    sig='func (c *Client) DownloadBlob(ctx context.Context, session *Session, accountID, blobID, name, contentType string) (io.ReadCloser, error) {'
    text=path.read_text(encoding='utf-8')
    if text.count(sig)!=1 or 'mcDownloadAtomicBlob' in text:
        raise g.GoferError('GOFER_ATOMIC_BLOB_UPSTREAM_CONTRACT_CHANGED')
    text=text.replace(sig,sig+'\n\tif mcAtomicInlineBlob(session, accountID) { return c.mcDownloadAtomicBlob(ctx, session, accountID, blobID) }',1)
    path.write_text(text,encoding='utf-8')
    for filename in ('atomic_blob.go','atomic_blob_test.go'):
        shutil.copyfile(root/'docker/gofer-atomic'/filename,path.parent/('mc_'+filename))
    # Test against the real upstream Client, Call and DownloadBlob in the
    # build stage before producing an installable candidate image.
    dockerfile=source/'Dockerfile'
    text=dockerfile.read_text(encoding='utf-8')
    anchor='COPY . .\n'
    if text.count(anchor)!=1:
        raise g.GoferError('GOFER_ATOMIC_BLOB_DOCKER_CONTRACT_CHANGED')
    dockerfile.write_text(text.replace(anchor,anchor+'RUN --mount=type=cache,target=/go/pkg/mod go test ./internal/mail/jmap -run "^TestMCAtomic" -count=1\n',1),encoding='utf-8')


def patch_atomic_identity(source, root):
    # Keep the native matcher and server-issued identity ID. Normalize only
    # the successful GetIdentities result, before any outgoing operation.
    path=source/'internal/mail/jmap/submission.go'
    text=path.read_text(encoding='utf-8')
    # The pinned upstream can have either one or two newlines before comments.
    pattern=r'(\treturn &result, nil\n}\n+// MatchIdentity)'
    if len(re.findall(pattern,text))!=1 or 'mcRepairAtomicIdentity' in text:
        raise g.GoferError('GOFER_ATOMIC_IDENTITY_UPSTREAM_CONTRACT_CHANGED')
    text=re.sub(pattern,lambda m:'\tif c.Auth != nil { mcRepairAtomicIdentity(session, accountID, &result) }\n'+m[0],text,count=1)
    path.write_text(text,encoding='utf-8')
    for filename in ('atomic_identity.go','atomic_identity_test.go'):
        shutil.copyfile(root/'docker/gofer-atomic'/filename,path.parent/('mc_'+filename))



def patch_atomic_upload(source, root):
    # Hook UploadBlob before the ordinary HTTP URL check. Keep the exact
    # native caller, MIME construction, import, and submission semantics.
    path=source/'internal/mail/jmap/submission.go'
    sig='func (c *Client) UploadBlob(ctx context.Context, session *Session, accountID, contentType string, data []byte) (string, error) {'
    text=path.read_text(encoding='utf-8')
    if text.count(sig)!=1 or 'mcUploadAtomicBlob' in text:
        raise g.GoferError('GOFER_ATOMIC_UPLOAD_UPSTREAM_CONTRACT_CHANGED')
    text=text.replace(sig,sig+'\n\tif mcAtomicInlineBlob(session, accountID) { return c.mcUploadAtomicBlob(ctx, session, accountID, contentType, data) }',1)
    path.write_text(text,encoding='utf-8')
    for filename in ('atomic_upload.go','atomic_upload_test.go'):
        shutil.copyfile(root/'docker/gofer-atomic'/filename,path.parent/('mc_'+filename))


def patch_atomic_send(source, root):
    path=source/'internal/mail/jmap_send.go'
    text=path.read_text(encoding='utf-8')
    anchor='\tif !since.IsZero() {\n\t\tstate, emailID, err := jmapSendOutcome('
    if text.count(anchor)!=1 or 'SendAtomicStructured' in text:
        raise g.GoferError('GOFER_ATOMIC_SEND_UPSTREAM_CONTRACT_CHANGED')
    hook="""\tif jmap.AtomicStructuredSend(session) {
        // Do not blindly retry an ambiguous historical submission. The structured
        // provider may serialize a different MIME original than the local copy.
        if !since.IsZero() { return "", errors.New("atomic earlier submission outcome requires reconciliation") }
        result, err := client.SendAtomicStructured(ctx, session, account, jmap.Outgoing{
            IdentityID: identity.ID, DraftsID: drafts, SentID: sent,
            Envelope: jmap.Envelope{MailFrom: from, RcptTo: to},
        }, raw)
        if err == nil { return result.EmailID, nil }
        var refused *jmap.SubmissionError
        if errors.As(err, &refused) { return "", notSent(err, retryableJMAPSubmissionErrors[refused.Type]) }
        return "", err
    }
"""
    path.write_text(text.replace(anchor,hook+anchor,1),encoding='utf-8')
    for filename in ('atomic_send.go','atomic_send_test.go'):
        shutil.copyfile(root/'docker/gofer-atomic'/filename,path.parent/'jmap'/('mc_'+filename))


def patch_atomic_receive(source, root):
    # Match the pinned managed worker contract, preserving queue, account
    # routing, storage publication and all other provider paths.
    directory=source/'internal/mail'
    worker=directory/'user_imap.go'; watches=directory/'user_imap_background.go'
    text=worker.read_text(encoding='utf-8'); background=watches.read_text(encoding='utf-8')
    def once(value, old, new):
        if value.count(old)!=1:
            raise g.GoferError('GOFER_ATOMIC_RECEIVE_UPSTREAM_CONTRACT_CHANGED')
        return value.replace(old,new,1)
    if 'mcAtomicHydrate' in text or 'mcAtomicManagedConfig' in background:
        raise g.GoferError('GOFER_ATOMIC_RECEIVE_UPSTREAM_CONTRACT_CHANGED')
    text=once(text,'\tbackgroundWake    chan struct{}','\tbackgroundWake    chan struct{}\n\tmcAtomicHydrateCursor map[string]int64')
    text=once(text,'func (s *UserIMAP) sync(ctx context.Context, owner, id string, repair, background bool) error {',
        'func (s *UserIMAP) sync(ctx context.Context, owner, id string, repair, background bool) error {\n\tmcHydrate := false\n\tdefer func(){ if mcHydrate && ctx.Err()==nil { s.mcAtomicHydrate(ctx,owner,id) } }()')
    text=once(text,'\t\treceiveErr = err\n\t\tif err == nil {',
        '\t\treceiveErr = err\n\t\tmcHydrate = background && err == nil && mcAtomicManagedConfig(scope.config)\n\t\tif err == nil {')
    text=once(text,'\t\t\tinterval = s.pollIntervalFor(owner, id, interval)\n\t\t}',
        '\t\t\tinterval = s.pollIntervalFor(owner, id, interval)\n\t\t}\n\t\tinterval = mcAtomicReceivePoll(scope.config, interval)')
    text=once(text,'\tbodyRepairCalendar\n)', '\tbodyRepairCalendar\n\tbodyEnsureOriginal\n)')
    text=once(text,'if mode == bodyEnsure {', 'if mode == bodyEnsure || mode == bodyEnsureOriginal {')
    text=once(text,'fetched = !force && db.IsBodyFetchedInternal(ctx, msgID)',
        'fetched = !force && db.IsBodyFetchedInternal(ctx, msgID)\n\t\t\t\tif mode == bodyEnsureOriginal { fetched = fetched && rawPath != "" }')
    text=once(text,'\t\tvar raw []byte\n\t\tif rawPath != "" && !force {',
        '\t\tif mode == bodyEnsureOriginal {\n\t\t\tif !mcAtomicManagedConfig(scope.config) { return errors.New("atomic hydration account changed") }\n\t\t\tvar enabled int\n\t\t\tif err := scope.call(ctx, func(db *storage.DB) error { return db.Read().QueryRowContext(ctx, `SELECT COALESCE(email_sync_enabled,1) FROM accounts WHERE id=?`, id).Scan(&enabled) }); err != nil { return err }\n\t\t\tif enabled != 1 { return errors.New("atomic hydration disabled") }\n\t\t}\n\t\tvar raw []byte\n\t\tif rawPath != "" && !force {')
    background=once(background,'\tjmapAccount := scope.config.Provider == providers.ProviderJMAP\n',
        '\tjmapAccount := scope.config.Provider == providers.ProviderJMAP\n\tif mcAtomicManagedConfig(scope.config) {\n\t\ts.stopWatchesLocked(scope.id)\n\t\ts.mu.Unlock()\n\t\treturn nil // Atomic uses bounded periodic reconciliation instead of broken SSE.\n\t}\n')
    worker.write_text(text,encoding='utf-8'); watches.write_text(background,encoding='utf-8')
    for filename in ('atomic_receive.go','atomic_receive_test.go'):
        shutil.copyfile(root/'docker/gofer-atomic'/filename,directory/('mc_'+filename))
    dockerfile=source/'Dockerfile'; text=dockerfile.read_text(encoding='utf-8')
    anchor='RUN --mount=type=cache,target=/go/pkg/mod go test ./internal/mail/jmap -run "^TestMCAtomic" -count=1\n'
    dockerfile.write_text(once(text,anchor,anchor+'RUN --mount=type=cache,target=/go/pkg/mod go test ./internal/mail -run "^TestMCAtomicReceive" -count=1\n'),encoding='utf-8')


def patch_atomic_personal_receive(source, root):
    """The personal server uses SyncOrchestrator, not UserIMAP."""
    directory=source/'internal/mail'
    sync=directory/'sync.go'
    handler=source/'internal/handler/handler.go'
    text=sync.read_text(encoding='utf-8')
    h=handler.read_text(encoding='utf-8')
    def fail(hook, count):
        print(f'MC_GOFER_ATOMIC personal receive source hook {hook}: matches={count}', flush=True)
        raise g.GoferError('GOFER_ATOMIC_PERSONAL_RECEIVE_UPSTREAM_CONTRACT_CHANGED:'+hook)
    def replace_one(value, pattern, replacement, hook):
        matches=list(re.finditer(pattern,value,re.MULTILINE))
        if len(matches)!=1:
            fail(hook,len(matches))
        return re.sub(pattern,replacement,value,count=1,flags=re.MULTILINE)
    def in_function(value, signature, edit, hook):
        # Scope the match to a single top-level Go declaration. The pinned
        # source uses unindented declarations and closing braces (gofmt).
        matches=list(re.finditer(signature,value,re.MULTILINE))
        if len(matches)!=1:
            fail(hook+'-function',len(matches))
        start=matches[0].start()
        end=re.search(r'^}',value[matches[0].end():],re.MULTILINE)
        if end is None:
            fail(hook+'-end',0)
        stop=matches[0].end()+end.end()
        return value[:start]+edit(value[start:stop])+value[stop:]
    if 'mcAtomicPersonalReceive' in text or 'SetMCAtomicPersonalHydrator' in h:
        fail('already-patched',1)
    text=replace_one(text,r'^type[ \t]+SyncOrchestrator[ \t]+struct[ \t]*\{[ \t]*$',
        lambda m:m[0]+'\n\tmcAtomicPersonalHydrator func(context.Context, string, int64) bool','struct')
    # Anchor to the functional branch instead of its human-readable log.
    text=in_function(text,r'^func \(o \*SyncOrchestrator\) startIDLEWatchers\(ctx context.Context, accountID string\)[ \t]*\{',
        lambda body:replace_one(body,r'^([ \t]+)if o\.shouldUseOutlookGraphMail\(cfg\)[ \t]*\{[ \t]*$',
            lambda m:m[1]+'if mcAtomicManagedConfig(cfg) { return }\n'+m[0],'watcher-policy'),'watcher')
    # The native worker's terminal wait is the lifecycle boundary. Do not
    # depend on adjacent log wording or on blank lines between statements.
    text=in_function(text,r'^func \(o \*SyncOrchestrator\) runAccountWorker\(ctx context.Context, accountID string, worker \*accountWorker\)[ \t]*\{',
        lambda body:replace_one(body,r'^([ \t]+)<-ctx\.Done\(\)[ \t]*$',
            lambda m:m[1]+'o.mcRFCPersonalReceive(ctx, accountID)\n'+m[1]+'o.mcAtomicPersonalReceive(ctx, accountID)\n'+m[0],'worker-wait'),'worker')
    # The constructor registration is uniquely identifiable by its existing
    # callback registration; tolerate formatting but require a single match.
    h=replace_one(h,r'^([ \t]+)syncer\.SetMutationWake\(h\.signalMessageMutationWorker\)[ \t]*$',
        lambda m:m[0]+'\n'+m[1]+'syncer.SetMCAtomicPersonalHydrator(h.mcAtomicPersonalHydrate)','handler-registration')
    print('MC_GOFER_ATOMIC personal receive source hooks verified: struct, watcher, worker, handler',flush=True)
    sync.write_text(text,encoding='utf-8'); handler.write_text(h,encoding='utf-8')
    shutil.copyfile(root/'docker/gofer-atomic/atomic_personal_receive.go',directory/'mc_atomic_personal_receive.go')
    shutil.copyfile(root/'docker/gofer-atomic/atomic_personal_receive_test.go',directory/'mc_atomic_personal_receive_test.go')
    shutil.copyfile(root/'docker/gofer-atomic/atomic_personal_handler.go',handler.parent/'mc_atomic_personal_handler.go')


def patch_local_source(source):
    # The exact source route, unlike the export worker, ignored download=0.
    # Keep the existing authenticated ownership check, native raw-path lookup,
    # and MIME response writer. A cache miss must not fall through to network.
    handler=source/'internal/handler/handler.go'
    route=source/'internal/handler/message_source.go'
    def once(text, old, new):
        if text.count(old)!=1:
            raise g.GoferError('GOFER_ATOMIC_LOCAL_SOURCE_CONTRACT_CHANGED')
        return text.replace(old,new,1)
    h=handler.read_text(encoding='utf-8')
    sig='func (h *Handler) fetchRawMessage(ctx context.Context, msgID int64) ([]byte, error) {'
    new=sig.replace('msgID int64)', 'msgID int64, mcLocalOnly ...bool)')
    h=once(h,sig,new)
    old='if bodyData == nil {\n\t\tinfo, err := h.db.GetMessageFetchInfoInternal(ctx, msgID)'
    h=once(h,old,'if bodyData == nil {\n\t\tif len(mcLocalOnly) > 0 && mcLocalOnly[0] { return nil, nil }\n\t\tinfo, err := h.db.GetMessageFetchInfoInternal(ctx, msgID)')
    t=route.read_text(encoding='utf-8')
    t=once(t,'data, err := h.fetchRawMessage(ctx, msgID)', 'mcLocalOnly := r.URL.Query().Get("download") == "0"\n\tif mcLocalOnly { w.Header().Set("X-MC-Gofer-Local-Source", "2") }\n\tdata, err := h.fetchRawMessage(ctx, msgID, mcLocalOnly)\n\tif mcLocalOnly && (err != nil || len(data) == 0) {\n\t\thttp.NotFound(w, r)\n\t\treturn 0, nil, false\n\t}')
    t=once(t,'data, err := h.userIMAP.ReadRawMessageForExport(r.Context(), h.userID(r.Context()), id, true)', 'mcLocalOnly := r.URL.Query().Get("download") == "0"\n\tif mcLocalOnly { w.Header().Set("X-MC-Gofer-Local-Source", "2") }\n\tdata, err := h.userIMAP.ReadRawMessageForExport(r.Context(), h.userID(r.Context()), id, !mcLocalOnly)')
    handler.write_text(h,encoding='utf-8')
    route.write_text(t,encoding='utf-8')


def inspect_image(image, *, role):
    print('MC_GOFER_ATOMIC checking image', role, flush=True)
    raw = g.docker('image', 'inspect', image, allow_missing=True)
    if raw is None:
        code = {'candidate': 'GOFER_ATOMIC_BUILT_IMAGE_MISSING',
                'configured': 'GOFER_ATOMIC_CONFIGURED_IMAGE_MISSING',
                'previous': 'GOFER_ATOMIC_PREVIOUS_IMAGE_MISSING'}[role]
        raise g.GoferError(code)
    return json.loads(raw)[0]


def previous_image_labels(record, obj):
    """A running container can outlive its image-store reference after a rebuild.

    Only accept the existing installation's independently inspected container,
    not the candidate or a mutable tag, as evidence of previous provenance.
    """
    previous=g.configured_image(record)
    raw=g.docker('image','inspect',previous,allow_missing=True)
    if raw is not None:
        return json.loads(raw)[0]['Config'].get('Labels') or {}
    if (not obj or obj.get('Image')!=previous
            or obj.get('Config',{}).get('Image')!=previous
            or (obj.get('Config',{}).get('Labels') or {}).get(g.LABEL)!=record['installation']):
        raise g.GoferError('GOFER_ATOMIC_PREVIOUS_CONTAINER_PROVENANCE_UNVERIFIED')
    labels=obj['Config'].get('Labels') or {}
    if labels.get('com.main-computer.gofer.base')!=g.IMAGE:
        raise g.GoferError('GOFER_ATOMIC_PREVIOUS_CONTAINER_PROVENANCE_UNVERIFIED')
    print('MC_GOFER_ATOMIC previous image reference missing; verified existing container provenance',flush=True)
    return labels


def retain_image(root, image):
    # Keep each generation named when the mutable candidate tag moves.
    if not re.fullmatch(r'sha256:[0-9a-f]{64}',image):
        raise g.GoferError('GOFER_ATOMIC_IMAGE_ID_INVALID')
    tag='mc-gofer-atomic-'+g.installation(root)+':'+image[7:]
    g.docker('image','tag',image,tag)
    raw=g.docker('image','inspect',tag)
    if json.loads(raw)[0]['Id']!=image:
        raise g.GoferError('GOFER_ATOMIC_RETAINED_IMAGE_MISMATCH')


def require_local_image(record):
    image=g.configured_image(record)
    if image==g.IMAGE:
        raise g.GoferError('GOFER_ATOMIC_IMAGE_REQUIRED')
    obj=inspect_image(image, role='configured')
    labels=obj['Config'].get('Labels') or {}
    if labels.get('com.main-computer.gofer.base')!=g.IMAGE or labels.get(LOCAL_SOURCE_LABEL)!=LOCAL_SOURCE_VERSION:
        raise g.GoferError('GOFER_ATOMIC_LOCAL_SOURCE_IMAGE_UPGRADE_REQUIRED')


def require_blob_image(record):
    require_local_image(record)
    labels=inspect_image(g.configured_image(record),role='configured')['Config'].get('Labels') or {}
    if labels.get(ATOMIC_BLOB_LABEL)!=ATOMIC_BLOB_VERSION:
        raise g.GoferError('GOFER_ATOMIC_BLOB_IMAGE_UPGRADE_REQUIRED')


def pinned_base_image():
    # Inspect the digest-qualified reference, never a mutable tag. Only an
    # actual missing-image response permits a pull; other Docker errors fail.
    raw=g.docker('image','inspect',g.IMAGE,allow_missing=True)
    if raw is None:
        print('MC_GOFER_ATOMIC pulling pinned base image',g.IMAGE,flush=True)
        try:
            g.docker('pull',g.IMAGE,timeout=1800)
        except g.GoferError as exc:
            raise g.GoferError('GOFER_ATOMIC_PINNED_IMAGE_PULL_FAILED') from exc
        raw=g.docker('image','inspect',g.IMAGE,allow_missing=True)
        if raw is None:
            raise g.GoferError('GOFER_ATOMIC_PINNED_IMAGE_REQUIRED')
    return json.loads(raw)[0]


def build(root, sdk_version):
    image=pinned_base_image(); labels=image['Config'].get('Labels') or {}
    revision=labels.get('org.opencontainers.image.revision','')
    if not re.fullmatch(r'[0-9a-f]{40}',revision): raise g.GoferError('GOFER_ATOMIC_PINNED_SOURCE_REVISION_UNAVAILABLE')
    with tempfile.TemporaryDirectory(prefix='mc-gofer-build-') as temp:
        source=Path(temp)/'gofer'
        print('MC_GOFER_ATOMIC source revision',revision,flush=True)
        command(['git','init',str(source)])
        command(['git','fetch','--depth=1',UPSTREAM,revision],cwd=source)
        command(['git','checkout','--detach','FETCH_HEAD'],cwd=source)
        if command(['git','rev-parse','HEAD'],cwd=source)!=revision: raise g.GoferError('GOFER_ATOMIC_SOURCE_MISMATCH')
        patch_local_source(source)
        patch_source(source,root,sdk_version)
        patch_atomic_blob(source,root)
        patch_atomic_identity(source,root)
        patch_atomic_upload(source,root)
        patch_atomic_send(source,root)
        patch_atomic_receive(source,root)
        patch_atomic_personal_receive(source,root)
        tag='mc-gofer-atomic:'+g.installation(root)
        prior=g.docker('image','inspect',tag,allow_missing=True)
        if prior is not None:
            old=json.loads(prior)[0]
            if (old['Config'].get('Labels') or {}).get('com.main-computer.gofer.base')!=g.IMAGE:
                raise g.GoferError('GOFER_ATOMIC_BUILD_IDENTITY_MISMATCH')
            retain_image(root,old['Id'])
        print('MC_GOFER_ATOMIC building native JMAP image',flush=True)
        report=root/'runtime/reports/mcel_email_gofer_migrate'/revision[:12]
        report.mkdir(parents=True,exist_ok=True)
        log=report/'build.log'
        print('MC_GOFER_ATOMIC BUILD LOG',log,flush=True)
        with log.open('w',encoding='utf-8') as out:
            proc=subprocess.run(['docker','build','--label','com.main-computer.gofer.base='+g.IMAGE,'--label','com.main-computer.gofer.atomic-sdk='+sdk_version,'--label',LOCAL_SOURCE_LABEL+'='+LOCAL_SOURCE_VERSION,'--label',ATOMIC_BLOB_LABEL+'='+ATOMIC_BLOB_VERSION,'--label',ATOMIC_IDENTITY_LABEL+'='+ATOMIC_IDENTITY_VERSION,'--label',ATOMIC_UPLOAD_LABEL+'='+ATOMIC_UPLOAD_VERSION,'--label',ATOMIC_SEND_LABEL+'='+ATOMIC_SEND_VERSION,'--label',ATOMIC_RECEIVE_LABEL+'='+ATOMIC_RECEIVE_VERSION,'--label',RFC_RECEIVE_LABEL+'='+RFC_RECEIVE_VERSION,'--tag',tag,str(source)],stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,timeout=3600)
        if proc.returncode: raise g.GoferError('GOFER_ATOMIC_BUILD_FAILED')
        built=json.loads(g.docker('image','inspect',tag))[0]['Id']
        g.configured_image({'image':built})
        retain_image(root,built)
        return built


def verify_cutover_store(root, record, path):
    # Validate the existing marker and migration journal. Do not enroll or
    # request remote sync. Compare the same previously verified local samples.
    if not g.local_store_mode(root):
        raise g.GoferError('GOFER_ATOMIC_CUTOVER_INVALID')
    journal=migration.load(migration.journal_path(root))
    accounts=journal['accounts']
    if not accounts:
        raise g.GoferError('GOFER_ATOMIC_CUTOVER_UNVERIFIED')
    client=g.authenticated(root,record,path)
    live=client.sending_accounts()
    for username,entry in accounts.items():
        account=entry.get('account')
        samples=entry.get('sample_hashes')
        if (entry.get('phase')!='verified' or live.get(account,{}).get('email')!=username+'@atomicmail.ai'
                or not isinstance(samples,dict) or not samples.get('all')):
            raise g.GoferError('GOFER_ATOMIC_CUTOVER_UNVERIFIED')
        for folder,hashes in samples.items():
            # An originally empty sample proves nothing about present mail.
            if hashes and not migration.local_sample(client,account,folder,hashes,hashed=True):
                raise g.GoferError('GOFER_ATOMIC_UPGRADE_LOCAL_PERSISTENCE_UNVERIFIED')
    print('MC_GOFER_ATOMIC existing cutover local samples verified',flush=True)


def verify_upgrade_store(root, record, path):
    # activate() holds the lifecycle lock and requires explicit replacement
    # authorization. Never restart from the standalone read-only verifier.
    outcome = g._recover_published_endpoint(record)
    try:
        verify_cutover_store(root, record, path)
    except (TimeoutError, URLError):
        if outcome == 'RESTARTED':
            raise
        # The read-only persistence witness may hit a forwarding failure
        # after the health check. Recheck once, never replay an install.
        g._recover_published_endpoint(record)
        verify_cutover_store(root, record, path)


def activate(root, image, *, authorize_post_cutover=False):
    with g._lifecycle_lock(root):
        path, record=g.state(root)
        require_local_image({'image':image})
        cutover=(path.parent/'atomic-cutover.json').exists()
        if g.configured_image(record)==image:
            existing = g.inspect(record)
            if existing and existing['State']['Running']:
                g._recover_published_endpoint(record)
            g._start(root)
            if cutover:
                verify_upgrade_store(root,record,path)
            return
        previous=g.configured_image(record)
        obj=g.inspect(record); name=g.container_name(record)
        if not obj: raise g.GoferError('GOFER_ATOMIC_EXISTING_CONTAINER_REQUIRED')
        if cutover and previous==g.IMAGE:
            raise g.GoferError('GOFER_ATOMIC_CUTOVER_IMAGE_MISMATCH')
        if previous!=g.IMAGE:
            labels=previous_image_labels(record,obj)
            if labels.get('com.main-computer.gofer.base')!=g.IMAGE:
                raise g.GoferError('GOFER_ATOMIC_ALREADY_CUSTOM_IMAGE')
            if cutover:
                if not authorize_post_cutover:
                    raise g.GoferError('GOFER_ATOMIC_UPGRADE_AFTER_CUTOVER_REFUSED')
                require_blob_image(record)
                require_blob_image({'image':image})
                candidate=inspect_image(image,role='candidate')['Config'].get('Labels') or {}
                if candidate.get(ATOMIC_IDENTITY_LABEL)!=ATOMIC_IDENTITY_VERSION:
                    raise g.GoferError('GOFER_ATOMIC_IDENTITY_IMAGE_UPGRADE_REQUIRED')
                if candidate.get(ATOMIC_UPLOAD_LABEL)!=ATOMIC_UPLOAD_VERSION:
                    raise g.GoferError('GOFER_ATOMIC_UPLOAD_IMAGE_UPGRADE_REQUIRED')
                if candidate.get(ATOMIC_SEND_LABEL)!=ATOMIC_SEND_VERSION:
                    raise g.GoferError('GOFER_ATOMIC_SEND_IMAGE_UPGRADE_REQUIRED')
                if candidate.get(ATOMIC_RECEIVE_LABEL)!=ATOMIC_RECEIVE_VERSION:
                    raise g.GoferError('GOFER_ATOMIC_RECEIVE_IMAGE_UPGRADE_REQUIRED')
                verify_upgrade_store(root,record,path)
                retain_image(root,previous)
                print('MC_GOFER_ATOMIC WARNING existing outgoing jobs may resume after upgrade',flush=True)
        suffix='-pre-atomic' if previous==g.IMAGE else '-pre-local-source-'+previous.split(':',1)[1][:12]
        backup=name+suffix; volume=name+'-data'; copy=volume+suffix
        if g.docker('container','inspect',backup,allow_missing=True) is not None or g.docker('volume','inspect',copy,allow_missing=True) is not None:
            raise g.GoferError('GOFER_ATOMIC_BACKUP_ALREADY_EXISTS')
        # Preflight both images before touching the existing service.
        pinned_base_image()
        retain_image(root,image)
        print('MC_GOFER_ATOMIC stopping Gofer and backing up existing volume',flush=True)
        old_env={k:v for k,v in (line.split('=',1) for line in obj['Config'].get('Env',[]) if '=' in line)}
        # Preserve the exact existing supported OAuth settings on replacement.
        envkeys=('GOOGLE_OAUTH_CLIENT_ID','GOOGLE_OAUTH_CLIENT_SECRET','MICROSOFT_OAUTH_CLIENT_ID','MICROSOFT_OAUTH_CLIENT_SECRET','MICROSOFT_OAUTH_TENANT')
        saved={k:os.environ.get(k) for k in envkeys}
        for k in envkeys:
            if k in old_env: os.environ[k]=old_env[k]
            else: os.environ.pop(k,None)
        try:
            g._stop(root)
            g.docker('volume','create',copy)
            g.docker('run','--rm','--user','0','--entrypoint','/bin/sh','--mount',f'type=volume,source={volume},target=/data,readonly','--mount',f'type=volume,source={copy},target=/backup',g.IMAGE,'-c','cp -a /data/. /backup/',timeout=900)
            g.docker('update','--restart=no',name)
            g.docker('rename',name,backup)
            _replace_private(path,json.dumps({**record,'image':image}).encode())
            # If startup fails, keep the original container and snapshot intact.
            # No automatic rollback after the new image may have written data.
            g._start(root)
            if cutover:
                new_path,new_record=g.state(root)
                verify_upgrade_store(root,new_record,new_path)
        finally:
            for k,v in saved.items():
                if v is None: os.environ.pop(k,None)
                else: os.environ[k]=v


def migrate(root, timeout):
    # MC CLI must be stopped throughout migration; do not expose both old and
    # new account inventories to active UI sessions during enrollment.
    path,record=g.state(root)
    require_blob_image(record)
    inventory=public.atomic_inventory(root)
    if not inventory: raise g.GoferError('GOFER_ATOMIC_NO_OWNED_ACCOUNTS')
    if not (path.parent/'atomic-cutover.json').exists():
        _replace_private(path.parent/'atomic-migration-pending.json',b'{"schema":1}')
    for i, aid in enumerate(sorted(inventory),1):
        print(f'MC_GOFER_ATOMIC account {i}/{len(inventory)} enroll and verify persistent messages',flush=True)
        migration.enroll_owned(root,aid[len(public.PREFIX):],timeout=timeout)
        print(f'MC_GOFER_ATOMIC account {i} PASS',flush=True)
    if set(public.atomic_inventory(root))!=set(inventory): raise g.GoferError('GOFER_ATOMIC_INVENTORY_CHANGED')
    # Confirm persistence across actual Gofer restart, without recreating the
    # volume or requesting a sync, then verify all bounded remote samples again.
    path,record=g.state(root); g.docker('restart',g.container_name(record),timeout=120)
    g.start(root)
    # Force the second proof to use cached local originals, not another remote scan.
    journal=migration.load(migration.journal_path(root)); c=g.authenticated(root,record,path)
    # Disable new Atomic bearer issuance during the restart proof. This
    # does not affect other providers, and is always undone on normal exit.
    # Refuse a stale proof marker until explicitly cleared by the operator.
    pause='/data/mc-atomic-auth/proof-offline'
    g.docker('exec',g.container_name(record),'sh','-c','umask 077; set -C; : > "$1"','sh',pause)
    try:
        for aid in inventory:
            entry=journal['accounts'][aid[len(public.PREFIX):]]
            if entry['phase']!='verified': raise g.GoferError('GOFER_ATOMIC_CUTOVER_UNVERIFIED')
            account=entry['account']
            if c.sending_accounts().get(account,{}).get('email')!=inventory[aid]['email']:
                raise g.GoferError('GOFER_ATOMIC_RESTART_IDENTITY_MISMATCH')
            for folder, hashes in entry['sample_hashes'].items():
                if not migration.local_sample(c,account,folder,hashes,hashed=True):
                    raise g.GoferError('GOFER_ATOMIC_RESTART_PERSISTENCE_UNVERIFIED')
    finally:
        g.docker('exec',g.container_name(record),'rm','-f',pause)
    _replace_private(path.parent/'atomic-cutover.json',json.dumps({'schema':1,'installation':g.installation(root),'verified':True}).encode())
    (path.parent/'atomic-migration-pending.json').unlink(missing_ok=True)
    print('MC_GOFER_ATOMIC CUTOVER PASS — local Gofer store only',flush=True)


def diagnose(root):
    print('MC_GOFER_ATOMIC checking Docker engine', flush=True)
    g.docker('version', '--format', '{{.Server.Version}}')
    print('MC_GOFER_ATOMIC Docker engine reachable', flush=True)
    _, record = g.state(root)
    configured = g.configured_image(record)
    refs = (('configured', configured),
            ('candidate', 'mc-gofer-atomic:'+g.installation(root)))
    result = {}
    for role, ref in refs:
        raw = g.docker('image', 'inspect', ref, allow_missing=True)
        if raw is None:
            result[role] = 'MISSING'
        else:
            obj = json.loads(raw)[0]
            labels = obj['Config'].get('Labels') or {}
            if labels.get('com.main-computer.gofer.base') == g.IMAGE and labels.get(LOCAL_SOURCE_LABEL) == LOCAL_SOURCE_VERSION:
                result[role] = 'READY'
            elif role == 'configured' and configured == g.IMAGE:
                result[role] = 'PINNED_BASE'
            else:
                result[role] = 'UPGRADE_REQUIRED'
        print('MC_GOFER_ATOMIC diagnostic', role, result[role], flush=True)
    try:
        obj = g.inspect(record)
        result['container'] = ('MISSING' if obj is None else
                               'RUNNING' if obj['State']['Running'] else 'STOPPED')
    except g.GoferError as exc:
        if str(exc) != 'GOFER_CONTAINER_IDENTITY_MISMATCH':
            raise
        result['container'] = 'IDENTITY_MISMATCH'
    print('MC_GOFER_ATOMIC diagnostic container', result['container'], flush=True)
    if result['configured']=='MISSING' and configured!=g.IMAGE and result['container'] in ('RUNNING','STOPPED'):
        try:
            previous_image_labels(record,obj)
            print('MC_GOFER_ATOMIC diagnostic upgrade provenance VERIFIED',flush=True)
        except g.GoferError as exc:
            if str(exc)!='GOFER_ATOMIC_PREVIOUS_CONTAINER_PROVENANCE_UNVERIFIED': raise
            print('MC_GOFER_ATOMIC diagnostic upgrade provenance UNVERIFIED',flush=True)
    return 0 if (result['configured'] == 'READY' and result['candidate'] == 'READY'
                 and result['container'] == 'RUNNING') else 2


def probe_body(client, mid, *, timeout=90):
    """One native message body diagnostic, no mail content in output or reports."""
    mid=g.message_id(mid)
    def request(label, path, method='GET', **kwargs):
        start=time.monotonic()
        result={}
        try:
            code, headers, raw=client.call(path,method,timeout=timeout,**kwargs)
            result={'http':code,'mime':code==200 and 'message/rfc822' in headers.get('Content-Type','').lower(),
                    'local_contract':headers.get('X-MC-Gofer-Local-Source')=='2'}
        except (OSError,ValueError,g.GoferError) as exc:
            result={'error':type(exc).__name__}
        result['ms']=round((time.monotonic()-start)*1000)
        print('MC_GOFER_ATOMIC BODY_PROBE',label,json.dumps(result,sort_keys=True),flush=True)
        return result
    path='/api/messages/'+mid
    before=request('local-before',path+'/source?download=0')
    if not before.get('local_contract'):
        raise g.GoferError('GOFER_LOCAL_SOURCE_CONTRACT_UNVERIFIED')
    if before.get('mime'): return 'ALREADY_CACHED'
    if before.get('http') not in (404,503):
        raise g.GoferError('GOFER_ATOMIC_LOCAL_SOURCE_PROBE_FAILED')
    remote=request('remote-original',path+'/source?download=1')
    # Source retrieval alone may not persist the original. Explicit native
    # full download is a separate operation; never copy MIME into MC storage.
    client.page('/')
    full=request('native-full-download',path+'/download-full','POST',form={},page='/')
    after=request('local-after',path+'/source?download=0')
    if not after.get('local_contract'):
        raise g.GoferError('GOFER_LOCAL_SOURCE_CONTRACT_UNVERIFIED')
    if after.get('mime'): return 'LOCAL_ORIGINAL_VERIFIED'
    if remote.get('mime'): return 'REMOTE_READ_OK_LOCAL_CACHE_UNVERIFIED'
    if full.get('http') in (200,202,204): return 'DOWNLOAD_ACCEPTED_ORIGINAL_UNVERIFIED'
    return 'REMOTE_ORIGINAL_AND_HYDRATION_UNVERIFIED'


def diagnose_body(root, timeout):
    # Only use an already journaled, identity-verified account. No enrollment,
    # service restart, remote writes or cutover marker changes.
    path,record=g.state(root)
    require_local_image(record)
    g.inspect(record,require_running=True)
    journal=migration.load(migration.journal_path(root))
    entries=[(name,row) for name,row in sorted(journal['accounts'].items())
             if row.get('phase') in ('enrolled','verified')]
    if not entries: raise g.GoferError('GOFER_ATOMIC_NO_ENROLLED_ACCOUNT')
    client=g.authenticated(root,record,path)
    senders=client.sending_accounts()
    for name,row in entries:
        account=row['account']
        if senders.get(account,{}).get('email')!=name+'@atomicmail.ai':
            raise g.GoferError('GOFER_ATOMIC_LOCAL_ACCOUNT_MISMATCH')
        rows,_,_=client.ids('all','',account)
        for item in rows[:20]:
            if str(item['account'])!=account:
                raise g.GoferError('GOFER_ATOMIC_LOCAL_ACCOUNT_MISMATCH')
            result=probe_body(client,item['id'],timeout=timeout)
            if result=='ALREADY_CACHED': continue
            print('MC_GOFER_ATOMIC BODY_PROBE RESULT',result,flush=True)
            print('MC_GOFER_ATOMIC sync diagnostics',json.dumps(migration.report_sync_signals(record),sort_keys=True),flush=True)
            return 0 if result=='LOCAL_ORIGINAL_VERIFIED' else 2
    print('MC_GOFER_ATOMIC BODY_PROBE NO_UNCACHED_SAMPLE',flush=True)
    return 0


def blob_stage(label, action):
    """Never print exception arguments: subprocess errors can contain secrets."""
    start=time.monotonic()
    print('MC_GOFER_ATOMIC BLOB_STAGE',label,'BEGIN',flush=True)
    try:
        value=action()
    except (subprocess.TimeoutExpired, TimeoutError):
        print('MC_GOFER_ATOMIC BLOB_STAGE',label,'TIMEOUT',flush=True)
        raise g.GoferError('GOFER_ATOMIC_BLOB_'+label.upper().replace('-','_')+'_TIMEOUT') from None
    except Exception as exc:
        print('MC_GOFER_ATOMIC BLOB_STAGE',label,'FAILED',type(exc).__name__,flush=True)
        raise
    print('MC_GOFER_ATOMIC BLOB_STAGE',label,'OK',round((time.monotonic()-start)*1000),'ms',flush=True)
    return value


def fresh_host_token(root, name):
    """Mint directly from the existing protected session, without npx or a JMAP call."""
    from urllib.request import Request, build_opener
    from urllib.error import HTTPError
    folder=public.slot(root,'atomicmail',name)
    at=migration.Atomic(folder/'credentials',name,'on-demand')
    # Read only: do not mutate token files used by another process.
    with g._auth_lock(migration._private_folder(folder/'mail-lock')/'lock'):
        migration._protect(at.credential,directory=False)
        cred=g._load_json(at.credential)
        at.check_inbox_identifier(cred)
        if not isinstance(cred.get('apiKey'),str) or not cred['apiKey']:
            raise g.GoferError('GOFER_ATOMIC_CREDENTIAL_INVALID')
        session_path=at.directory/'session.jwt'
        if not session_path.is_file(): raise g.GoferError('GOFER_ATOMIC_HOST_SESSION_MISSING')
        migration._protect(session_path,directory=False)
        session=session_path.read_text(encoding='utf-8').strip()
    if len(session)>32768 or not re.fullmatch(r'[\w-]+\.[\w-]+\.[\w-]+',session):
        raise g.GoferError('GOFER_ATOMIC_HOST_SESSION_INVALID')
    req=Request('https://auth.atomicmail.ai/api/v1/capability',method='POST',headers={'Authorization':'Bearer '+session})
    try:
        with build_opener(g.NoRedirect()).open(req,timeout=12) as response:
            auth=response.headers.get('Authorization','')
    except HTTPError as exc:
        raise g.GoferError('GOFER_ATOMIC_HOST_MINT_HTTP_'+str(exc.code)) from None
    scheme,_,token=auth.partition(' ')
    if scheme.lower()!='bearer' or len(token)>32768 or not re.fullmatch(r'[\w-]+\.[\w-]+\.[\w-]+',token):
        raise g.GoferError('GOFER_ATOMIC_HOST_MINT_INVALID')
    return token


def renew_blob_token(container_name, slot, expected):
    """Renew using the installed pinned SDK in an isolated credential directory.

    The captured stdout contains a short-lived token. Never log it or raw
    subprocess output; the caller receives the token separately.
    """
    script=(Path(__file__).parent/'mcel_email_gofer_auth_probe.js').read_text(encoding='utf-8')
    script+='\nmodule.exports.renew(JSON.parse(require("node:fs").readFileSync(0,"utf8"))).then(r=>console.log(JSON.stringify(r))).catch(()=>console.log(JSON.stringify({error:"RENEWAL_FAILED"})));'
    try:
        proc=subprocess.run(['docker','exec','-i',container_name,'node','-e',script],
                            input=json.dumps({'slot':slot,'expected':expected}),
                            capture_output=True,text=True,encoding='utf-8',timeout=150)
        raw=json.loads(proc.stdout) if proc.returncode==0 else {'error':'RENEWAL_PROCESS_FAILED'}
    except subprocess.TimeoutExpired: raw={'error':'RENEWAL_PROCESS_TIMEOUT'}
    except (OSError,ValueError,subprocess.SubprocessError): raw={'error':'RENEWAL_PROCESS_FAILED'}
    if not isinstance(raw,dict): raw={'error':'RENEWAL_PROCESS_FAILED'}
    token=raw.get('token')
    if not isinstance(token,str) or len(token)>32768 or not re.fullmatch(r'[\w-]+\.[\w-]+\.[\w-]+',token): token=None
    # Strict allowlist, not merely removal of the token field.
    report={}
    errors={'INVALID_BINDING','CREDENTIAL_INVALID','CREDENTIAL_UNAVAILABLE','CREDENTIAL_IDENTITY_MISMATCH',
            'SESSION_RENEWAL_NOT_VERIFIED','RENEWAL_EXECUTION_FAILED','RENEWAL_FAILED',
            'RENEWAL_PROCESS_FAILED','RENEWAL_PROCESS_TIMEOUT'}
    if isinstance(raw.get('error'),str) and raw['error'] in errors: report['error']=raw['error']
    for name in ('session_valid','capability_valid'):
        if type(raw.get(name)) is bool: report[name]=raw[name]
    sdk=raw.get('sdk')
    if isinstance(sdk,dict) and isinstance(sdk.get('result'),str) and sdk['result'] in {'OK','TIMEOUT','AUTH_REJECTED','RATE_LIMITED','CHALLENGE_OR_POW','TRANSPORT','SDK_ERROR'}:
        report['sdk']={'result':sdk['result']}
        if type(sdk.get('ms')) is int: report['sdk']['ms']=sdk['ms']
    mint=raw.get('mint')
    if isinstance(mint,dict):
        report['mint']={k:mint[k] for k in ('http','ms') if type(mint.get(k)) is int}
        if mint.get('error')=='TRANSPORT': report['mint']['error']='TRANSPORT'
    if not token and 'error' not in report: report['error']='SESSION_RENEWAL_NOT_VERIFIED'
    if 'error' in report: token=None
    print('MC_GOFER_ATOMIC AUTH_RENEWAL',json.dumps(report,sort_keys=True),flush=True)
    return token


def diagnose_blob(root):
    """Independent provider probes; host SDK failures never block container evidence."""
    path,record=blob_stage('state',lambda:g.state(root))
    blob_stage('image',lambda:require_local_image(record))
    blob_stage('container',lambda:g.inspect(record,require_running=True))
    journal=blob_stage('journal',lambda:migration.load(migration.journal_path(root)))
    entries=[(name,row) for name,row in sorted(journal['accounts'].items()) if row.get('phase') in ('enrolled','verified')]
    if not entries: raise g.GoferError('GOFER_ATOMIC_NO_ENROLLED_ACCOUNT')
    client=blob_stage('owner-session',lambda:g.authenticated(root,record,path))
    senders=blob_stage('account-binding',client.sending_accounts)
    name,row=entries[0]
    if senders.get(row['account'],{}).get('email')!=name+'@atomicmail.ai':
        raise g.GoferError('GOFER_ATOMIC_LOCAL_ACCOUNT_MISMATCH')
    script=(Path(__file__).parent/'mcel_email_gofer_blob_probe.js').read_text(encoding='utf-8')
    script+='\nmodule.exports.probe(JSON.parse(require("node:fs").readFileSync(0,"utf8"))).then(r=>console.log(JSON.stringify(r))).catch(()=>console.log(JSON.stringify({error:"PROBE_FAILED"})));'
    base={'expected':name+'@atomicmail.ai'}
    container=['docker','exec','-i',g.container_name(record),'node','-e',script]
    node=shutil.which('node.exe' if os.name=='nt' else 'node')
    def run_probe(label,cmd,auth):
        print('MC_GOFER_ATOMIC BLOB_PROBE',label,'BEGIN',flush=True)
        try:
            p=subprocess.run(cmd,input=json.dumps({**base,**auth}),capture_output=True,text=True,encoding='utf-8',timeout=90)
            report=json.loads(p.stdout) if not p.returncode else {'error':'PROBE_PROCESS_FAILED'}
        except subprocess.TimeoutExpired: report={'error':'PROBE_PROCESS_TIMEOUT'}
        except (OSError,ValueError,subprocess.SubprocessError): report={'error':'PROBE_EXECUTION_FAILED'}
        print('MC_GOFER_ATOMIC BLOB_PROBE',label,json.dumps(report,sort_keys=True),flush=True)
        return report
    # Container first: never require host SDK, credential lock, or host Node.
    reports=[run_probe('container-gofer-token',container,{'slot':row['slot']})]
    try:
        token=blob_stage('host-capability',lambda:fresh_host_token(root,name))
    except Exception as exc:
        code=str(exc)
        print('MC_GOFER_ATOMIC BLOB_PROBE host-session mint failed',code if re.fullmatch(r'GOFER_ATOMIC_[A-Z0-9_]+',code) else type(exc).__name__,flush=True)
        # An expired session requires a new login with the existing API key.
        # Do not rerun an unbounded host SDK or mutate the live token directory.
        token=None
        if not any(any(x.get('download',{}).get('identity_match') or x.get('inline',{}).get('identity_match') for x in r.get('samples',[])) for r in reports):
            token=blob_stage('existing-account-renewal',lambda:renew_blob_token(g.container_name(record),row['slot'],base['expected']))
    if token:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(run_probe,'container-fresh',container,{'token':token})]
            if node: futures.append(pool.submit(run_probe,'host-fresh',[node,'-e',script],{'token':token}))
            else: print('MC_GOFER_ATOMIC BLOB_PROBE host-fresh SKIPPED NODE_REQUIRED',flush=True)
            reports.extend(f.result() for f in futures)
    print('MC_GOFER_ATOMIC sync diagnostics',json.dumps(migration.report_sync_signals(record),sort_keys=True),flush=True)
    return 0 if any(any(x.get('download',{}).get('identity_match') or x.get('inline',{}).get('identity_match') for x in r.get('samples',[])) for r in reports) else 2


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=('build','install','migrate','status','diagnose','diagnose-body','diagnose-blob'))
    p.add_argument('--root',default='.')
    p.add_argument('--sdk-version',default='')
    p.add_argument('--authorize-gofer-replacement',action='store_true')
    p.add_argument('--authorize-enrollment',action='store_true')
    p.add_argument('--authorize-post-cutover-upgrade',action='store_true')
    p.add_argument('--sync-timeout',type=int,default=300)
    a=p.parse_args(argv); root=Path(a.root).resolve()
    try:
        if a.action=='build':
            version=a.sdk_version
            if not version:
                try:
                    _, rec=g.state(root)
                    if g.configured_image(rec)!=g.IMAGE:
                        labels=previous_image_labels(rec,g.inspect(rec))
                        if labels.get('com.main-computer.gofer.base')==g.IMAGE:
                            version=labels.get('com.main-computer.gofer.atomic-sdk','')
                except g.GoferError as exc:
                    if str(exc)!='GOFER_NOT_CONFIGURED': raise
            if not version:
                npm=shutil.which('npm.cmd' if os.name=='nt' else 'npm')
                if not npm: raise g.GoferError('GOFER_ATOMIC_SDK_VERSION_REQUIRED')
                version=command([npm,'view',SDK,'version'],timeout=90)
            print('MC_GOFER_ATOMIC IMAGE',build(root,version))
        elif a.action=='install':
            if not a.authorize_gofer_replacement: raise g.GoferError('GOFER_ATOMIC_REPLACEMENT_AUTHORIZATION_REQUIRED')
            image=inspect_image('mc-gofer-atomic:'+g.installation(root), role='candidate')
            if (image['Config'].get('Labels') or {}).get('com.main-computer.gofer.base')!=g.IMAGE:
                raise g.GoferError('GOFER_ATOMIC_BUILD_IDENTITY_MISMATCH')
            if (image['Config'].get('Labels') or {}).get(ATOMIC_BLOB_LABEL)!=ATOMIC_BLOB_VERSION:
                raise g.GoferError('GOFER_ATOMIC_BLOB_IMAGE_UPGRADE_REQUIRED')
            if (image['Config'].get('Labels') or {}).get(ATOMIC_IDENTITY_LABEL)!=ATOMIC_IDENTITY_VERSION:
                raise g.GoferError('GOFER_ATOMIC_IDENTITY_IMAGE_UPGRADE_REQUIRED')
            if (image['Config'].get('Labels') or {}).get(ATOMIC_UPLOAD_LABEL)!=ATOMIC_UPLOAD_VERSION:
                raise g.GoferError('GOFER_ATOMIC_UPLOAD_IMAGE_UPGRADE_REQUIRED')
            if (image['Config'].get('Labels') or {}).get(ATOMIC_SEND_LABEL)!=ATOMIC_SEND_VERSION:
                raise g.GoferError('GOFER_ATOMIC_SEND_IMAGE_UPGRADE_REQUIRED')
            if (image['Config'].get('Labels') or {}).get(ATOMIC_RECEIVE_LABEL)!=ATOMIC_RECEIVE_VERSION:
                raise g.GoferError('GOFER_ATOMIC_RECEIVE_IMAGE_UPGRADE_REQUIRED')
            activate(root,image['Id'],authorize_post_cutover=a.authorize_post_cutover_upgrade); print('MC_GOFER_ATOMIC INSTALL PASS')
        elif a.action=='migrate':
            if not a.authorize_enrollment: raise g.GoferError('GOFER_ATOMIC_ENROLLMENT_AUTHORIZATION_REQUIRED')
            if not 1<=a.sync_timeout<=3600: raise ValueError('GOFER_ATOMIC_INVALID_TIMEOUT')
            migrate(root,a.sync_timeout)
        elif a.action=='diagnose':
            return diagnose(root)
        elif a.action=='diagnose-blob':
            return diagnose_blob(root)
        elif a.action=='diagnose-body':
            return diagnose_body(root, max(1,min(120,a.sync_timeout)))
        else:
            journal=migration.load(migration.journal_path(root))
            try: mode='LOCAL_STORE' if g.local_store_mode(root) else 'NOT_CUT_OVER'
            except g.GoferError as exc: mode=str(exc)
            print('MC_GOFER_ATOMIC', mode, 'phases='+json.dumps([x['phase'] for x in journal['accounts'].values()]))
        return 0
    except (g.GoferError, ValueError, OSError, subprocess.SubprocessError) as exc:
        # Preserve stable error codes; emit only allowlisted Docker metadata.
        cause=exc
        seen=set()
        while cause is not None and id(cause) not in seen:
            seen.add(id(cause))
            if isinstance(cause,g.GoferDockerError):
                print('MC_GOFER_ATOMIC DOCKER_DIAGNOSTIC',json.dumps(cause.diagnostic()),flush=True)
                break
            cause=cause.__cause__
        code=str(exc)
        print('MC_GOFER_ATOMIC BLOCKED',code if re.fullmatch(r'[A-Z][A-Z0-9_]{1,100}',code) else type(exc).__name__)
        return 2
    except Exception as exc:
        print('MC_GOFER_ATOMIC BLOCKED',type(exc).__name__)
        return 2

if __name__=='__main__': raise SystemExit(main())
