"""Read only the explicitly enrolled persisted editor files. Never follow a
callback URL, create a save grant, write a source file, or accept browser bytes.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re
from .revision_group_store import GroupError, fail, sha, direct, read_bytes
from .revision_group_runner import scheduler_lock

def document_record(relative,data):
    try:v=json.loads(data)
    except (ValueError,UnicodeError):fail('GROUP_DOCUMENT_UNVERIFIED','Persisted draft is not valid JSON.')
    if not isinstance(v,dict) or v.get('format')!=1 or not isinstance(v.get('path'),str) or not isinstance(v.get('html'),str) or not isinstance(v.get('layout'),dict) or not isinstance(v.get('updated_at'),str):fail('GROUP_DOCUMENT_UNVERIFIED','Persisted draft does not match the editor storage contract.')
    identity=v['path']
    if re.fullmatch(r'new:[0-9a-f]{32}',identity):expected='created/'+identity[4:]+'.json'
    elif identity=='':expected='scratchpad.json'
    else:expected='pretty_docs/'+hashlib.sha256(identity.encode()).hexdigest()+'.json'
    if relative!=expected:fail('GROUP_DOCUMENT_IDENTITY_MISMATCH','Persisted draft identity does not match enrolled source.')
    return v

class SavedSources:
    def __init__(self,store,roots,journal=None,mode=None):self.store=store;self.roots=roots;self.journal=journal;self.mode=mode
    def observe(self,m):
        root=self.roots.get(m['kind'])
        if root is None or root!=Path(m['source_root']):fail('GROUP_SOURCE_ROOT_CHANGED','Enrolled editor storage root changed.',409)
        path=direct(root,m['source'],allow_missing=True)
        if not path.exists():return None
        if m['kind']=='document':
            data=read_bytes(path);document_record(m['source'],data)
            # Atomic candidate draft replacement provides a complete persisted
            # record. It does not prove every editor event or cross-process CAS.
            return self.store.capture('document',m['source'],None,data)
        if self.journal is None:fail('GROUP_SAVE_FENCE_REQUIRED','Spreadsheet source requires the existing authenticated save journal.',403)
        try:state=self.journal.current(path,mode=self.mode)
        except Exception as exc:fail('GROUP_SAVE_FENCE_CONFLICT','Workbook and ordered save journal cannot be verified: '+type(exc).__name__,409)
        if state is None:return None # no authenticated editor registration yet
        data=read_bytes(path)
        if sha(data)!=state['sha']:fail('GROUP_SOURCE_BUSY','Workbook changed while observing save journal; retry next tick.',409)
        # Ensure the journal still matches the same accepted save generation.
        try:again=self.journal.current(path,mode=self.mode)
        except Exception:fail('GROUP_SAVE_FENCE_CONFLICT','Workbook journal changed during observation.',409)
        if again!=state:fail('GROUP_SOURCE_BUSY','Another save completed while observing the workbook.',409)
        token=sha(json.dumps({'key':state['key'],'accepted':state['accepted'],'closed':state['final_closed'],'sha':state['sha']},sort_keys=True).encode())
        return self.store.capture('spreadsheet',m['source'],token,data)
    def poll(self,*,stopping=lambda:False):
        summary={'captured':0,'duplicates':0,'errors':[],'busy':False}
        with scheduler_lock(self.store.root) as locked:
            if not locked:summary['busy']=True;return summary
            for g in self.store.list():
                if stopping():break
                if g.get('archived'):continue
                for m in g['members']:
                    if stopping():break
                    try:
                        r=self.observe(m)
                        if r:summary['duplicates' if r['duplicate'] else 'captured']+=1
                    except Exception as exc:
                        code=getattr(exc,'code','GROUP_SOURCE_OBSERVATION_FAILED');self.store.note_error(g['id'],code)
                        summary['errors'].append({'group_id':g['id'],'member_id':m['id'],'code':code,'detail':str(exc)[:250] if isinstance(exc,GroupError) else type(exc).__name__})
        return summary
