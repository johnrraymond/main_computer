"""Bounded, exact-object historical reads. No checkout, filters, or network."""
from __future__ import annotations

import base64
from datetime import date
import difflib
import re

from .service import clean_text, fail, decode, path_fields
from .selected import MAX_FILE, parse_entries, sha, verify_direct_metadata

OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})\Z')
REF_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,127}\Z')
MAX_CHUNK = 128 * 1024
MAX_PATCH = 64 * 1024


def historical_path(value):
    # Historical path syntax must not depend on the current working tree.
    value = clean_text(value, 'historical path', 1024)
    parts = value.split('/')
    if any(not p or p in ('.','..') or p.casefold()=='.git' or p.endswith((' ','.')) or
           '~' in p or any(c in p for c in '\\:<>|?*"') or
           re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?',p) for p in parts):
        fail('INVALID_SELECTION','Expected a portable literal repository-relative path.')
    try: value.encode('utf-8')
    except UnicodeError: fail('INVALID_SELECTION','Expected UTF-8 path.')
    return value


def exact_commit(service, root, oid):
    if not isinstance(oid,str) or not OID.fullmatch(oid):
        fail('INVALID_REVISION','Supply an exact full commit object ID.')
    fmt=service.git.run(root,'rev-parse','--show-object-format')[1].strip()
    if (fmt,len(oid)) not in ((b'sha1',40),(b'sha256',64)):
        fail('INVALID_REVISION','Commit ID must match the repository object format.')
    resolved_rc,resolved=service.git.run(root,'rev-parse','--verify','--end-of-options',oid,allow=(0,128))
    if resolved_rc or resolved.strip()!=oid.encode():
        fail('REVISION_NOT_FOUND','Commit object not found in this repository.',404)
    rc, kind = service.git.run(root,'cat-file','-t',oid,allow=(0,128))
    if rc or kind.strip()!=b'commit':
        fail('REVISION_NOT_FOUND','Commit object not found in this repository.',404)
    return oid


def tree_entry(service,root,oid,path):
    path=historical_path(path)
    # -r is intentional: a directory is not a historical file.
    raw=service.git.run(root,'--literal-pathspecs','ls-tree','-r','-z',oid,'--',path)[1]
    return parse_entries(raw,tree=True).get(path.encode())


def blob(service,root,entry):
    if entry is None: return None
    mode,oid=entry
    if mode not in ('100644','100755'):
        fail('UNSUPPORTED_ENTRY','Only regular historical file blobs can be retrieved.',422)
    size=int(service.git.run(root,'cat-file','-s',oid)[1])
    if size>MAX_FILE: fail('CONTENT_TOO_LARGE','Historical file exceeds 16 MiB.',422)
    data=service.git.run(root,'cat-file','blob',oid,output_limit=MAX_FILE)[1]
    if len(data)!=size: fail('CONTENT_UNVERIFIED','Historical blob size mismatch.',409)
    return data


def metadata(fields):
    if len(fields)!=7 or not OID.fullmatch(decode(fields[0])):
        fail('HISTORY_UNVERIFIED','Malformed history record.',422)
    return dict(zip(('oid','parents','author_name','author_email','authored_at','committed_at','subject'),
                    [decode(fields[0]),decode(fields[1]).split(),*[decode(x) for x in fields[2:]]]))


class History:
    FORMAT='%H%x00%P%x00%an%x00%ae%x00%aI%x00%cI%x00%s'
    def __init__(self,service,pid):
        self.s=service
        with service.db() as db:
            row,self.root=service.record(db,pid)
            self.project=service.public(row)
        verify_direct_metadata(self.root)
        service.git.require(self.root)

    def git(self,*args,**kw): return self.s.git.run(self.root,*args,**kw)[1]
    def commit(self,oid): return exact_commit(self.s,self.root,oid)

    def history(self,*,anchor=None,path=None,follow=False,author=None,search=None,since=None,until=None,offset=0,limit=20):
        if path is not None: path=historical_path(path)
        if follow and path is None: fail('INVALID_QUERY','Rename following requires a single file path.')
        if follow and any(x is not None for x in (author,search,since,until)):
            fail('INVALID_QUERY','Rename following cannot be combined with history filters in this tranche.')
        if follow and offset+limit>1000:
            fail('OBSERVATION_TOO_LARGE','Rename following is limited to the first 1000 history records.',422)
        if offset and not anchor: fail('ANCHOR_REQUIRED','Pin pagination to the returned commit anchor.')
        if anchor is not None: self.commit(anchor)
        else: anchor=self.s.git.state(self.root)['head_oid']
        if not anchor: return {'anchor':None,'revisions':[],'next_offset':None,'follow':follow}
        args=['--literal-pathspecs','log','--no-show-signature','--no-use-mailmap','--no-ext-diff','--no-textconv','--topo-order','--full-history' if not follow else '--follow','--fixed-strings','-z',f'--skip={0 if follow else offset}',f'--max-count={offset+limit+1 if follow else limit+1}']
        if follow: args+=['--name-status','--root','-M','-l1000']
        else: args+=['--no-follow']
        for flag,value in (('author',author),('grep',search)):
            if value is not None: args.append('--'+flag+'='+clean_text(value,flag,128))
        for flag,value in (('since',since),('until',until)):
            if value is not None:
                try:
                    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value): raise ValueError()
                    date.fromisoformat(value)
                except (ValueError,TypeError): fail('INVALID_QUERY','Date must be YYYY-MM-DD (UTC).')
                args.append('--'+('since-as-filter' if flag=='since' else flag)+'='+value+('T00:00:00Z' if flag=='since' else 'T23:59:59Z'))
        raw=self.git(*args,'--format='+('%x00' if follow else '')+self.FORMAT,anchor,'--',*([path] if path else []))
        tokens=raw.split(b'\0'); rows=[]; i=0
        if tokens and tokens[-1]==b'': tokens.pop()
        while i<len(tokens):
            if follow:
                if tokens[i]!=b'': fail('HISTORY_UNVERIFIED','Invalid rename history framing.',422)
                i+=1
            row=metadata(tokens[i:i+7]);i+=7
            if follow:
                changes=[]
                while i<len(tokens) and tokens[i]!=b'':
                    status=decode(tokens[i].lstrip(b'\n'));i+=1
                    if not re.fullmatch(r'[ACDMRTUXB][0-9]*',status): fail('HISTORY_UNVERIFIED','Invalid rename history status.',422)
                    n=2 if status.startswith(('R','C')) else 1
                    if i+n>len(tokens): fail('HISTORY_UNVERIFIED','Truncated rename history.',422)
                    item={'status':status,**path_fields(tokens[i+n-1])}
                    if n==2: item['old_path']=decode(tokens[i]);item['old_path_hex']=tokens[i].hex()
                    changes.append(item);i+=n
                row['path_changes']=changes
            rows.append(row)
        if follow: rows=rows[offset:]
        return {'anchor':anchor,'revisions':rows[:limit],'next_offset':offset+limit if len(rows)>limit else None,
                'follow':follow,'rename_detection':'heuristic' if follow else None,'graph_scope':'selected_anchor_and_filters'}

    def detail(self,oid):
        self.commit(oid)
        raw=self.git('show','--no-patch','--no-show-signature','--no-use-mailmap','--format='+self.FORMAT+'%x00%B',oid,'--')
        fields=raw.split(b'\0',7)
        if len(fields)!=8: fail('HISTORY_UNVERIFIED','Malformed commit record.',422)
        row=metadata(fields[:7]);row['message']=decode(fields[7]).rstrip('\n')
        return row

    def refs(self,offset=0,limit=40):
        raw=self.git('for-each-ref','--sort=refname','--format=%(refname)%00%(objectname)%00%(objecttype)%00%(*objectname)%00%(*objecttype)','refs/heads','refs/remotes','refs/tags')
        rows=[]
        for line in raw.splitlines():
            fields=line.split(b'\0')
            if len(fields)!=5: fail('HISTORY_UNVERIFIED','Malformed ref record.',422)
            rows.append(dict(zip(('ref','oid','object_type','peeled_oid','peeled_type'),map(decode,fields))))
        return {'refs':rows[offset:offset+limit],'next_offset':offset+limit if offset+limit<len(rows) else None,
                'head':self.s.git.state(self.root),'pagination_is_live':True}

    def content(self,oid,path,offset=0,limit=MAX_CHUNK):
        self.commit(oid); entry=tree_entry(self.s,self.root,oid,path)
        if entry is None: fail('HISTORICAL_FILE_NOT_FOUND','Path does not exist at this revision.',404)
        data=blob(self.s,self.root,entry)
        if offset>len(data): fail('INVALID_QUERY','Offset exceeds historical file size.')
        chunk=data[offset:offset+limit]
        return {'revision':oid,'path':path,'blob_oid':entry[1],'mode':entry[0],'size':len(data),'sha256':sha(data),'offset':offset,
                'encoding':'base64','data':base64.b64encode(chunk).decode('ascii'),'next_offset':offset+len(chunk) if offset+len(chunk)<len(data) else None}

    def compare(self,before,after,offset=0,limit=40,path=None,website_scope=None):
        self.commit(before);self.commit(after)
        if path is not None: path=historical_path(path)
        raw=self.git('--literal-pathspecs','diff-tree','--no-commit-id','-r','--raw','-z','--no-abbrev','--no-ext-diff','--no-textconv','--ignore-submodules=none','-M','-l1000',before,after,'--')
        tokens=raw.split(b'\0');rows=[];i=0
        while i<len(tokens) and tokens[i]:
            fields=tokens[i].split();i+=1
            if len(fields)!=5 or not fields[0].startswith(b':'): fail('HISTORY_UNVERIFIED','Malformed tree delta.',422)
            status=decode(fields[4]);n=2 if status.startswith(('R','C')) else 1
            if i+n>len(tokens)-1: fail('HISTORY_UNVERIFIED','Truncated tree delta.',422)
            item={'status':status,'before_mode':decode(fields[0][1:]),'after_mode':decode(fields[1]),'before_oid':decode(fields[2]),'after_oid':decode(fields[3]),**path_fields(tokens[i+n-1])}
            if n==2: item.update(old_path=decode(tokens[i]),old_path_hex=tokens[i].hex())
            rows.append(item);i+=n
        if path is not None:
            key=path.encode()
            def matches(item):
                keys=[bytes.fromhex(item['path_hex'])]
                if 'old_path_hex' in item: keys.append(bytes.fromhex(item['old_path_hex']))
                return any(k==key or k.startswith(key+b'/') for k in keys)
            rows=[row for row in rows if matches(row)]
        if website_scope is not None:
            from .website_scope import admitted_change
            rows=[row for row in rows if admitted_change(website_scope,row)]
        return {'before':before,'after':after,'changes':rows[offset:offset+limit],'total':len(rows),'next_offset':offset+limit if offset+limit<len(rows) else None,'rename_detection':'heuristic'}

    def file_compare(self,before,after,path,old_path=None):
        self.commit(before);self.commit(after)
        old_path=old_path or path
        a=tree_entry(self.s,self.root,before,old_path);b=tree_entry(self.s,self.root,after,path)
        if a is None and b is None: fail('HISTORICAL_FILE_NOT_FOUND','Neither revision contains the selected path.',404)
        x=blob(self.s,self.root,a);y=blob(self.s,self.root,b)
        def describe(entry,data):
            return None if entry is None else {'mode':entry[0],'blob_oid':entry[1],'size':len(data),'sha256':sha(data)}
        result={'before':describe(a,x),'after':describe(b,y),'old_path':old_path,'path':path,'changed':a!=b,'patch':None}
        try:
            if b'\0' in (x or b'') or b'\0' in (y or b''): raise UnicodeError()
            # Keep quadratic diff work tightly bounded. Binary bytes can always be retrieved independently.
            if len(x or b'')+len(y or b'')>MAX_PATCH or (x or b'').count(b'\n')+(y or b'').count(b'\n')>2000:
                return {**result,'classification':'not_rendered_size_limit'}
            left=(x or b'').decode('utf-8');right=(y or b'').decode('utf-8')
        except UnicodeError: return {**result,'classification':'binary_or_non_utf8'}
        left_lines=left.splitlines(keepends=True);right_lines=right.splitlines(keepends=True)
        if len(left_lines)+len(right_lines)>2000:
            return {**result,'classification':'not_rendered_size_limit'}
        patch=''.join(difflib.unified_diff(left_lines,right_lines,fromfile=old_path,tofile=path))
        return {**result,'classification':'utf8_text','patch':patch if len(patch.encode())<=MAX_PATCH else None,'patch_omitted':len(patch.encode())>MAX_PATCH}
