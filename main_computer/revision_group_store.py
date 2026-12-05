"""Durable opt-in editor revision groups. No Git execution or HTTP authority here.

Only trusted server save adapters may submit bytes. SQLite records snapshots and
job state before any revision operation is submitted. The executor is injected
by the accepted revision service, never by an HTTP caller.
"""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import time
import uuid

MAX_FILE=16*1024*1024
MAX_PENDING=256*1024*1024
MAX_MEMBERS=32
MAX_GROUPS=100
MAX_BATCH=32*1024*1024
ID=re.compile(r'[0-9a-f]{32}\Z')
SHA=re.compile(r'[0-9a-f]{64}\Z')
OID=re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})\Z')
SEG=re.compile(r'[A-Za-z0-9][A-Za-z0-9_. -]{0,127}\Z')
TERMINAL={'succeeded','cancelled'}

class GroupError(Exception):
    def __init__(self,code,message,status=422):super().__init__(message);self.code=code;self.status=status

def fail(code,message,status=422):raise GroupError(code,message,status)
def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True)
def sha(data):return hashlib.sha256(data).hexdigest()
def valid_id(value):
    if not isinstance(value,str) or not ID.fullmatch(value):fail('INVALID_GROUP_ID','Expected exact 32-hex identifier.',400)
    return value

def fields(value,required):
    if not isinstance(value,dict) or set(value)!=set(required):fail('INVALID_GROUP_INPUT','Expected exactly '+', '.join(required)+'.',400)
    return value

def relative(value):
    if not isinstance(value,str) or len(value)>512 or '\\' in value:fail('INVALID_MEMBER_PATH','Expected portable relative file path.')
    parts=value.split('/')
    if any(not SEG.fullmatch(p) or p.endswith((' ','.')) or p.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))} for p in parts):fail('INVALID_MEMBER_PATH','Unsafe relative file path.')
    return value

def direct(root,path,*,allow_missing=False):
    root=Path(root).resolve(strict=True);p=root
    for part in relative(path).split('/'):
        p=p/part
        try:st=p.lstat()
        except FileNotFoundError:
            if allow_missing:continue
            raise
        if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400 or not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)):
            fail('INDIRECT_MEMBER_PATH','Symlink, junction or special file refused.')
    if p.exists() and not p.is_file():fail('INVALID_MEMBER_PATH','Member must be a regular file.')
    return p

def read_bytes(path):
    with Path(path).open('rb') as f:data=f.read(MAX_FILE+1)
    if len(data)>MAX_FILE:fail('GROUP_CONTENT_TOO_LARGE','Saved file exceeds 16 MiB limit.')
    return data

def policy(value):
    fields(value,('commit','quiet_seconds','max_delay_seconds','publication'))
    mode=value['commit'];quiet=value['quiet_seconds'];delay=value['max_delay_seconds'];pub=value['publication']
    if mode not in ('manual','on_save','debounced','interval') or type(quiet) is not int or type(delay) is not int or not 0<=quiet<=3600 or not 0<=delay<=86400:fail('INVALID_GROUP_POLICY','Invalid commit mode or timing.')
    if mode in ('manual','on_save') and (quiet or delay):fail('INVALID_GROUP_POLICY','Manual and on-save modes require zero delays.')
    if mode=='debounced' and not 1<=quiet<=delay:fail('INVALID_GROUP_POLICY','Debounce requires 1 <= quiet <= maximum delay.')
    if mode=='interval' and (quiet!=0 or delay<1):fail('INVALID_GROUP_POLICY','Interval requires positive maximum delay and zero quiet time.')
    if pub is not None:
        fields(pub,('target','binding_version','policy_version','branch'))
        if not isinstance(pub['target'],str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',pub['target']) or type(pub['binding_version']) is not int or pub['binding_version']<1 or type(pub['policy_version']) is not int or pub['policy_version']<0 or not isinstance(pub['branch'],str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,127}',pub['branch']):fail('INVALID_GROUP_POLICY','Publication must pin exact target, versions and branch.')
    return value

MANUAL={'commit':'manual','quiet_seconds':0,'max_delay_seconds':0,'publication':None}

def members(value):
    if not isinstance(value,list) or not 1<=len(value)<=MAX_MEMBERS:fail('INVALID_GROUP_MEMBERS','Select 1 to 32 exact editor files.')
    out=[];sources=set();paths=set()
    for m in value:
        fields(m,('kind','source','path'));kind=m['kind'];src=relative(m['source']);path=relative(m['path'])
        suffix='.json' if kind=='document' else '.xlsx' if kind=='spreadsheet' else None
        if not suffix or not src.lower().endswith(suffix) or not path.lower().endswith(suffix):fail('INVALID_GROUP_MEMBER','Only backend document draft JSON and XLSX workbooks are supported.')
        key=(kind,src.casefold())
        if key in sources or path.casefold() in paths:fail('DUPLICATE_GROUP_MEMBER','Duplicate member or destination.')
        if any(path.casefold().startswith(p+'/') or p.startswith(path.casefold()+'/') for p in paths):fail('INVALID_GROUP_MEMBER','Conflicting destination paths.')
        sources.add(key);paths.add(path.casefold());out.append({'id':uuid.uuid4().hex,'kind':kind,'source':src,'path':path})
    return out

class GroupStore:
    def __init__(self,state_root,clock=time.time):
        self.root=Path(state_root).resolve();self.root.mkdir(parents=True,exist_ok=True);self.path=self.root/'revision-groups.sqlite3';self.clock=clock
        with self.db(True) as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS groups(id TEXT PRIMARY KEY, pid TEXT UNIQUE NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources(kind TEXT NOT NULL, source TEXT NOT NULL, gid TEXT NOT NULL, mid TEXT NOT NULL, PRIMARY KEY(kind,source));
CREATE TABLE IF NOT EXISTS saves(seq INTEGER PRIMARY KEY AUTOINCREMENT,gid TEXT NOT NULL,mid TEXT NOT NULL,token TEXT NOT NULL,sha TEXT NOT NULL,at REAL NOT NULL,state TEXT NOT NULL,job TEXT, data BLOB, UNIQUE(gid,mid,token));
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,gid TEXT NOT NULL,state TEXT NOT NULL,payload TEXT NOT NULL,created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS jobs_group ON jobs(gid,created);
CREATE INDEX IF NOT EXISTS saves_group ON saves(gid,state,seq);''')
    @contextmanager
    def db(self,write=False):
        db=sqlite3.connect(self.path,timeout=5,isolation_level=None);db.row_factory=sqlite3.Row
        try:
            db.execute('PRAGMA busy_timeout=5000');db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN');yield db;db.commit()
        except BaseException:db.rollback();raise
        finally:db.close()
    @staticmethod
    def decode(row):return json.loads(row['payload']) if row else None
    def group(self,db,gid):
        valid_id(gid);row=db.execute('SELECT payload FROM groups WHERE id=?',(gid,)).fetchone()
        if not row:fail('GROUP_NOT_FOUND','Revision group not found.',404)
        return self.decode(row)
    def job(self,db,jid):
        valid_id(jid);row=db.execute('SELECT payload FROM jobs WHERE id=?',(jid,)).fetchone()
        if not row:fail('GROUP_JOB_NOT_FOUND','Revision group job not found.',404)
        return self.decode(row)
    def active(self,db,gid):
        rows=db.execute("SELECT payload FROM jobs WHERE gid=? AND state NOT IN ('succeeded','cancelled') ORDER BY created LIMIT 2",(gid,)).fetchall()
        if len(rows)>1:fail('GROUP_LEDGER_CONFLICT','Multiple active jobs; inspect ledger.',409)
        return self.decode(rows[0]) if rows else None
    def save_group(self,db,g):db.execute('UPDATE groups SET version=?,payload=? WHERE id=?',(g['version'],canonical(g),g['id']))
    def save_job(self,db,j):db.execute('UPDATE jobs SET state=?,payload=? WHERE id=?',(j['state'],canonical(j),j['id']))
    def create(self,pid,project_version,title,raw_members,*,validate):
        valid_id(pid)
        if type(project_version) is not int or project_version<1 or not isinstance(title,str) or not 1<=len(title.strip())<=128 or any(ord(c)<32 for c in title):fail('INVALID_GROUP_INPUT','Expected version and bounded group name.')
        ms=members(raw_members)
        with self.db(True) as db:
            if db.execute('SELECT COUNT(*) FROM groups').fetchone()[0]>=MAX_GROUPS:fail('GROUP_LIMIT','Too many revision groups.')
            if db.execute('SELECT 1 FROM groups WHERE pid=?',(pid,)).fetchone():fail('GROUP_PROJECT_IN_USE','One dedicated repository per revision group.',409)
            for m in ms:
                if db.execute('SELECT 1 FROM sources WHERE kind=? AND source=?',(m['kind'],m['source'].casefold())).fetchone():fail('GROUP_SOURCE_IN_USE','Editor source already belongs to another group.',409)
            root=validate(pid,project_version,ms)
            g={'id':uuid.uuid4().hex,'project_id':pid,'project_version':project_version,'root_identity':str(root),'name':title.strip(),'version':1,'members':ms,'policy':dict(MANUAL),'paused':False,'archived':False,'created_at':self.clock(),'last_error':None}
            db.execute('INSERT INTO groups VALUES(?,?,?,?)',(g['id'],pid,1,canonical(g)))
            for m in ms:db.execute('INSERT INTO sources VALUES(?,?,?,?)',(m['kind'],m['source'].casefold(),g['id'],m['id']))
            return g
    def list(self):
        with self.db() as db:return [self.decode(r) for r in db.execute('SELECT payload FROM groups ORDER BY id')]
    def details(self,gid):
        with self.db() as db:
            g=self.group(db,gid);j=self.active(db,gid);n=db.execute("SELECT COUNT(*) FROM saves WHERE gid=? AND state='pending'",(gid,)).fetchone()[0]
            return {'group':g,'active_job':j,'pending_saves':n}
    def jobs(self,gid,limit=50):
        if type(limit) is not int or not 1<=limit<=100:fail('INVALID_QUERY','Job limit must be 1..100.')
        with self.db() as db:
            self.group(db,gid);return [self.decode(r) for r in db.execute('SELECT payload FROM jobs WHERE gid=? ORDER BY rowid DESC LIMIT ?',(gid,limit))]
    def update_policy(self,gid,version,value,*,validate):
        policy(value)
        with self.db(True) as db:
            g=self.group(db,gid);self.check_version(g,version)
            if g.get('archived'):fail('GROUP_ARCHIVED','Group is archived.',409)
            if self.active(db,gid):fail('GROUP_BUSY','Finish or explicitly resolve the active job before changing policy.',409)
            validate(g,value);g['policy']=value;g['version']+=1;g['last_error']=None;self.save_group(db,g);return g
    @staticmethod
    def check_version(g,version):
        if type(version) is not int or g['version']!=version:fail('STALE_VERSION','Revision group changed.',412)
    def pause(self,gid,version,paused):
        if type(paused) is not bool:fail('INVALID_GROUP_INPUT','Explicit pause boolean required.')
        with self.db(True) as db:
            g=self.group(db,gid);self.check_version(g,version)
            if g.get('archived'):fail('GROUP_ARCHIVED','Group is archived.',409)
            g['paused']=paused;g['version']+=1;self.save_group(db,g);return g
    def rename(self,gid,version,title):
        if not isinstance(title,str) or not 1<=len(title.strip())<=128 or any(ord(c)<32 for c in title):fail('INVALID_GROUP_INPUT','Bounded name required.')
        with self.db(True) as db:
            g=self.group(db,gid);self.check_version(g,version)
            if g.get('archived'):fail('GROUP_ARCHIVED','Group is archived.',409)
            g['name']=title.strip();g['version']+=1;self.save_group(db,g);return g
    def add_members(self,gid,version,raw,*,validate):
        ms=members(raw)
        with self.db(True) as db:
            g=self.group(db,gid);self.check_version(g,version)
            if g.get('archived') or self.active(db,gid):fail('GROUP_BUSY','Group must be unarchived and idle to add members.',409)
            if len(g['members'])+len(ms)>MAX_MEMBERS:fail('GROUP_LIMIT','Group member limit exceeded.')
            existing={m['path'].casefold() for m in g['members']}
            for m in ms:
                p=m['path'].casefold()
                if p in existing or any(p.startswith(x+'/') or x.startswith(p+'/') for x in existing):fail('DUPLICATE_GROUP_MEMBER','Destination overlaps existing group member.',409)
                if db.execute('SELECT 1 FROM sources WHERE kind=? AND source=?',(m['kind'],m['source'].casefold())).fetchone():fail('GROUP_SOURCE_IN_USE','Editor source already belongs to another group.',409)
                existing.add(p)
            validate(g,ms)
            for m in ms:db.execute('INSERT INTO sources VALUES(?,?,?,?)',(m['kind'],m['source'].casefold(),gid,m['id']))
            g['members']+=ms;g['version']+=1;self.save_group(db,g);return g
    def archive(self,gid,version):
        with self.db(True) as db:
            g=self.group(db,gid);self.check_version(g,version)
            if self.active(db,gid) or db.execute("SELECT 1 FROM saves WHERE gid=? AND state='pending'",(gid,)).fetchone():fail('GROUP_BUSY','Preserve pending saves and finish active job before archival.',409)
            g['archived']=True;g['paused']=True;g['version']+=1;db.execute('DELETE FROM sources WHERE gid=?',(gid,));self.save_group(db,g);return g
    def source_member(self,kind,source):
        with self.db() as db:
            row=db.execute('SELECT gid,mid FROM sources WHERE kind=? AND source=?',(kind,relative(source).casefold())).fetchone()
            if not row:return None
            g=self.group(db,row['gid']);m=next(m for m in g['members'] if m['id']==row['mid'])
            if m['source']!=source:fail('SOURCE_IDENTITY_CHANGED','Source spelling changed.',409)
            return g,m
    def capture(self,kind,source,token,data):
        """Trusted internal call only; never expose arbitrary bytes/receipt via HTTP."""
        if (token is not None and (not isinstance(token,str) or not SHA.fullmatch(token))) or not isinstance(data,bytes) or len(data)>MAX_FILE:fail('INVALID_SAVE_RECEIPT','Invalid trusted saved-byte receipt.')
        h=sha(data)
        with self.db(True) as db:
            row=db.execute('SELECT gid,mid FROM sources WHERE kind=? AND source=?',(kind,relative(source).casefold())).fetchone()
            if not row:return None
            gid,mid=row['gid'],row['mid'];g=self.group(db,gid)
            if g.get('archived'):return None
            m=next(m for m in g['members'] if m['id']==mid)
            if m['source']!=source:fail('SOURCE_IDENTITY_CHANGED','Source spelling changed.',409)
            last=db.execute('SELECT seq,sha FROM saves WHERE gid=? AND mid=? ORDER BY seq DESC LIMIT 1',(gid,mid)).fetchone()
            if token is None:token=sha(f"observed:{last['seq'] if last else 0}:{h}".encode())
            same=db.execute('SELECT seq,sha,state FROM saves WHERE gid=? AND mid=? AND token=?',(gid,mid,token)).fetchone()
            if same:
                if same['sha']!=h:fail('SAVE_RECEIPT_CONFLICT','Same save receipt has different bytes.',409)
                return {'duplicate':True,'seq':same['seq'],'sha256':h}
            if last and last['sha']==h:return {'duplicate':True,'seq':last['seq'],'sha256':h}
            # Preserve any in-flight job's bytes; coalesce only pending saves.
            # Superseded records retain identity/hash, not duplicate blob storage.
            db.execute("UPDATE saves SET state='superseded',data=NULL WHERE gid=? AND mid=? AND state='pending'",(gid,mid))
            used=db.execute('SELECT COALESCE(SUM(length(data)),0) FROM saves WHERE data IS NOT NULL').fetchone()[0]
            if used+len(data)>MAX_PENDING:fail('GROUP_QUEUE_FULL','Pending snapshot quota exceeded.',503)
            seq=db.execute('INSERT INTO saves(gid,mid,token,sha,at,state,job,data) VALUES(?,?,?,?,?,?,?,?)',(gid,mid,token,h,self.clock(),'pending',None,data)).lastrowid
            return {'duplicate':False,'seq':seq,'sha256':h}
    def enqueue(self,gid,*,manual=False,version=None):
        with self.db(True) as db:
            g=self.group(db,gid)
            if manual:self.check_version(g,version)
            if g['paused'] or g.get('archived'):return None
            existing=self.active(db,gid)
            if existing:return existing if not manual else fail('GROUP_BUSY','Revision group already has an active job.',409)
            rows=db.execute("SELECT seq,mid,sha,at,length(data) AS size FROM saves WHERE gid=? AND state='pending' ORDER BY seq",(gid,)).fetchall()
            if not rows:return None
            p=g['policy'];now=self.clock()
            if not manual:
                if p['commit']=='manual':return None
                first=db.execute("SELECT MIN(at) FROM saves WHERE gid=? AND state IN ('pending','superseded') AND seq>COALESCE((SELECT MAX(seq) FROM saves WHERE gid=? AND state='committed'),0)",(gid,gid)).fetchone()[0]
                first=first if first is not None else rows[0]['at'];last=max(r['at'] for r in rows)
                if p['commit']=='debounced' and now<min(last+p['quiet_seconds'],first+p['max_delay_seconds']):return None
                if p['commit']=='interval' and now<first+p['max_delay_seconds']:return None
            if sum(r['size'] for r in rows)>MAX_BATCH:fail('GROUP_BATCH_TOO_LARGE','Pending group batch exceeds 32 MiB; split group or resolve explicitly.')
            previous=[self.decode(r) for r in db.execute('SELECT payload FROM jobs WHERE gid=? ORDER BY rowid DESC LIMIT 10001',(gid,))]
            if len(previous)>10000:fail('GROUP_HISTORY_LIMIT','Group history requires explicit retention review.',409)
            base=next((x['commit_revision'] for x in previous if x.get('commit_revision') and x.get('commit_operation_id')),None)
            j={'expected_base':base,'id':uuid.uuid4().hex,'group_id':gid,'project_id':g['project_id'],'project_version':g['project_version'],'policy':p,'state':'waiting','phase':'commit','created_at':now,'updated_at':now,'attempt':0,'retry_count':0,'not_before':now,'snapshots':[{'seq':r['seq'],'member_id':r['mid'],'sha256':r['sha'],'size':r['size']} for r in rows],'base_head':None,'base_recorded':False,'plan':None,'operation_id':None,'commit_revision':None,'commit_operation_id':None,'publication_operation_id':None,'error':None}
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)',(j['id'],gid,j['state'],canonical(j),now))
            for r in rows:db.execute("UPDATE saves SET state='claimed',job=? WHERE seq=? AND state='pending'",(j['id'],r['seq']))
            return j
    def snapshots(self,j):
        with self.db() as db:
            out={}
            for s in j['snapshots']:
                row=db.execute('SELECT data,sha,job,state FROM saves WHERE seq=?',(s['seq'],)).fetchone()
                if not row or row['job']!=j['id'] or row['state']!='claimed' or row['data'] is None or sha(row['data'])!=s['sha256']:fail('GROUP_SNAPSHOT_UNVERIFIED','Claimed saved bytes cannot be verified.',409)
                out[s['member_id']]=row['data']
            return out
    def finish(self,db,j):
        j['state']='succeeded';j['phase']='done';j['updated_at']=self.clock();j['error']=None;self.save_job(db,j)
        db.execute("UPDATE saves SET state='committed',data=NULL WHERE job=? AND state='claimed'",(j['id'],))
    def note_error(self,gid,code):
        with self.db(True) as db:
            g=self.group(db,gid);g['last_error']={'code':code,'at':self.clock()};self.save_group(db,g)
    def completed_revisions(self,gid):
        with self.db() as db:
            self.group(db,gid)
            # Include successful local commits even if later publication blocked.
            rows=db.execute('SELECT payload FROM jobs WHERE gid=? ORDER BY rowid DESC LIMIT 10001',(gid,)).fetchall()
            if len(rows)>10000:fail('GROUP_HISTORY_LIMIT','Group history requires explicit retention review.',409)
            return [j for row in rows if (j:=self.decode(row)).get('commit_revision') and j.get('commit_operation_id')]
