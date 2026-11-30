"""Authenticated Wallet read models, review and durable recovery.

This is a projection of existing Hub/SLH/RPC authority, not a ledger or signer.
Only server-observed evidence is archived. Browser claims never confirm funds.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
import uuid

from main_computer.org_credit_transfer import ADDRESS, canonical_transfer_intent, verify_transfer_signature

SCHEMA = 'mcel.wallet.backend.v1'
ROUTE = '/api/applications/wallet/backend'
HASH = re.compile(r'0x[0-9a-fA-F]{64}\Z')
ZERO = '0x' + '0' * 40
BALANCES = ('available_credit_wei','held_credit_wei','spent_credit_wei','earned_credit_wei','bridge_completed_credit_wei')
MAX_RECORDS = 100000  # explicit capacity; no silent eviction, including pending
MAX_EXPORT = 500  # bounded JSON pages; gateway response limit is 2 MB


class WalletBackendError(Exception):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code, self.status = code, status


def require(ok, code='INVALID_WALLET_REQUEST', status=400):
    if not ok:
        raise WalletBackendError(code, status)


def exact(data, keys):
    require(type(data) is dict and set(data) == set(keys))


def wallet(value):
    require(isinstance(value,str) and ADDRESS.fullmatch(value) and value != ZERO,'INVALID_WALLET_ADDRESS')
    return value


def units(value, positive=False):
    require(isinstance(value,str) and re.fullmatch(r'0|[1-9][0-9]{0,77}',value) is not None,'INVALID_AMOUNT')
    n = int(value)
    require(n < 2**256 and (not positive or n>0),'INVALID_AMOUNT')
    return n


def encode(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def timestamp(value):
    if type(value) is int and 0 <= value < 2**40:
        return value
    if isinstance(value,str) and value:
        try:
            dt=datetime.fromisoformat(value.replace('Z','+00:00'))
            if dt.tzinfo is not None:
                return int(dt.timestamp())
        except (ValueError,OverflowError,OSError):
            pass
    return None


def scalar(value):
    return value[:512] if isinstance(value,str) else value if type(value) in (int,bool) else None


def projection(data, fields):
    return {k:scalar(data[k]) for k in fields if k in data and scalar(data[k]) is not None}


def profile(network):
    from main_computer.hub_networks import load_hub_network_registry
    registry=load_hub_network_registry()
    require(isinstance(network,str) and network in registry.networks,'UNKNOWN_WALLET_NETWORK')
    return registry.get(network)


def registered_network(binding):
    from main_computer.hub_networks import load_hub_network_registry
    for name,p in load_hub_network_registry().networks.items():
        if p.hub_url.rstrip('/')==binding.get('hub_url','').rstrip('/') and str(p.chain_id)==binding.get('chain_id'):
            return name
    return 'ORG custom Hub'


def scope(network, address, hub='', cluster='', chain='', target='user'):
    return {'network':network,'wallet':address,'hub':hub,'cluster_id':cluster,'chain_id':chain,'target':target}


def scope_key(s):
    return digest(s)


def event(s, kind, status, evidence, *, source, event_id=None, when=None):
    return {'schema':'mcel.wallet.evidence.v1','id':event_id or uuid.uuid4().hex,
            'scope':s,'type':kind,'status':status,'source':source,'time':when,
            'recorded_at':int(time.time()),'evidence':evidence}


class Store:
    """One OS-owner/installation authority, not one temporary browser session.

    Existing bootstrap owner ACLs protect the DB and its rollback journal.
    No read proofs or admin credentials are accepted into the archive.
    """
    def __init__(self, root):
        from main_computer.auth_bootstrap import _private_folder, _protect
        root=_private_folder(Path(root))
        self.path=root/'wallet.sqlite3'
        if self.path.is_symlink() or (hasattr(self.path,'is_junction') and self.path.is_junction()):
            raise PermissionError('WALLET_STORAGE_REPARSE_POINT')
        with self.db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS snapshots(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS watches(network TEXT NOT NULL,wallet TEXT NOT NULL,PRIMARY KEY(network,wallet));
            CREATE TABLE IF NOT EXISTS pending(singleton INTEGER PRIMARY KEY CHECK(singleton=1),payload TEXT NOT NULL);
            ''')
        _protect(self.path,directory=False)

    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def _add(self,db,e,*,final=False):
        if db.execute('SELECT 1 FROM events WHERE id=?',(e['id'],)).fetchone():
            return False
        # Reserve space for the final receipt even if other observations reach capacity.
        require(final or db.execute('SELECT count(*) FROM events').fetchone()[0]<MAX_RECORDS,'WALLET_ARCHIVE_CAPACITY',507)
        db.execute('INSERT INTO events(id,payload) VALUES(?,?)',(e['id'],encode(e)))
        return True

    def record(self,e):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if self._add(db,e): self._invalidate_receipt_balances(db,e)

    def _invalidate_receipt_balances(self,db,e):
        if not (e['type']=='transfer-receipt' and e['status']=='CONFIRMED' or e['type']=='native-receipt' and e['status'] in ('CONFIRMED','FAILED')): return
        s=e['scope'];recipient=e['evidence'].get('recipient_wallet_address',e['evidence'].get('recipient'))
        for sid,payload in db.execute('SELECT id,payload FROM snapshots').fetchall():
            row=json.loads(payload);old=row['scope']
            if old['wallet'] not in (s['wallet'],recipient): continue
            if e['type']=='transfer-receipt' and (old['cluster_id'],old['chain_id'])==(s['cluster_id'],s['chain_id']):
                if 'balance' in row:
                    row['last_verified_balance']=row.pop('balance');row['last_verified_at']=row.get('ledger_observed_at') or row['observed_at']
                row['creditState']='REFRESH_REQUIRED_AFTER_TRANSFER'
            elif e['type']=='native-receipt' and (old['network'],old['chain_id'])==(s['network'],s['chain_id']):
                if 'nativeWei' in row: row['last_verified_native_wei']=row.pop('nativeWei')
                row['nativeState']='REFRESH_REQUIRED_AFTER_TRANSFER'
            else: continue
            db.execute('UPDATE snapshots SET payload=? WHERE id=?',(encode(row),sid))

    def observation(self,s,summary,view=None):
        now=int(time.time())
        snap={'id':scope_key(s),'scope':s,'observed_at':now,**summary}
        # Repeated periodic unchanged observation has no new audit event.
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            prev=db.execute('SELECT payload FROM snapshots WHERE id=?',(snap['id'],)).fetchone()
            previous=json.loads(prev[0]) if prev else None
            # Scope changes or a failed observation must not leave an older
            # alias of the same source eligible for current totals.
            for sid,payload in db.execute('SELECT id,payload FROM snapshots').fetchall():
                if sid==snap['id']: continue
                prior=json.loads(payload);old=prior['scope']
                same_source=(old['target']==s['target'] and (s['target']!='user' or (old['network'],old['wallet'])==(s['network'],s['wallet'])))
                if same_source:
                    prior['superseded']=True
                    db.execute('UPDATE snapshots SET payload=? WHERE id=?',(encode(prior),sid))
            if previous and 'balance' not in snap:
                if 'balance' in previous:
                    snap['last_verified_balance']=previous['balance'];snap['last_verified_at']=previous.get('ledger_observed_at') or previous['observed_at']
                elif 'last_verified_balance' in previous:
                    snap['last_verified_balance']=previous['last_verified_balance'];snap['last_verified_at']=previous['last_verified_at']
            def comparison(v):
                return {k:value for k,value in v.items() if k not in ('observed_at','ledger_observed_at','diagnostic','checkpoint')}
            if previous is None or comparison(previous)!=comparison(snap):
                self._add(db,event(s,'observation',summary.get('creditState','UNAVAILABLE'),summary,source='wallet-observation',when=now))
            db.execute('INSERT OR REPLACE INTO snapshots VALUES(?,?)',(snap['id'],encode(snap)))
            if not view:
                return
            # Hub transaction/deposit IDs are ledger-scoped, not endpoint labels.
            ledger=[s['cluster_id'],s['chain_id'],s['wallet']]
            for row in view.get('transactions',[]):
                if not isinstance(row,dict) or not isinstance(row.get('transaction_id'),str) or not row['transaction_id']:
                    continue
                evidence=projection(row,('transaction_id','transaction_type','credit_wei','created_at','deposit_id'))
                tid=row['transaction_id']
                if tid.endswith((':out',':in')):
                    evidence['receipt_id']=tid.rsplit(':',1)[0]
                self._add(db,event(s,'ledger-transaction','LEDGER_RECORDED',evidence,source='hub-ledger',event_id=digest(['ledger',ledger,tid]),when=timestamp(row.get('created_at'))))
            for row in view.get('bridge_deposits',[]):
                if not isinstance(row,dict) or not isinstance(row.get('deposit_id'),str) or not row['deposit_id']:
                    continue
                evidence=projection(row,('deposit_id','chain_id','contract_address','deposit_amount_units','status','created_at','completion_tx_hash','funding_tx_hash'))
                self._add(db,event(s,'bridge-deposit',str(row.get('status','UNKNOWN')),evidence,source='hub-ledger',event_id=digest(['deposit',ledger,evidence]),when=timestamp(row.get('created_at'))))

    def invalidate_target(self,target,diagnostic):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            for sid,payload in db.execute('SELECT id,payload FROM snapshots').fetchall():
                row=json.loads(payload)
                if row['scope']['target']==target:
                    if 'balance' in row:
                        row['last_verified_balance']=row.pop('balance');row['last_verified_at']=row.get('ledger_observed_at') or row['observed_at']
                    row['creditState']='UNAVAILABLE';row['managedSigner']=False;row['diagnostic']=diagnostic
                    db.execute('UPDATE snapshots SET payload=? WHERE id=?',(encode(row),sid))

    def watches(self):
        with self.db() as db:
            return [{'network':n,'wallet':w} for n,w in db.execute('SELECT network,wallet FROM watches ORDER BY network,wallet')]

    def watch(self,network,address,add):
        profile(network);wallet(address)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if add:
                require(db.execute('SELECT count(*) FROM watches').fetchone()[0]<1000 or db.execute('SELECT 1 FROM watches WHERE network=? AND wallet=?',(network,address)).fetchone(),'WALLET_WATCH_CAPACITY',409)
                if db.execute('INSERT OR IGNORE INTO watches VALUES(?,?)',(network,address)).rowcount:
                    self._add(db,event(scope(network,address),'watch','ADDED',{},source='local-wallet-inventory',when=int(time.time())))
            else:
                if db.execute('DELETE FROM watches WHERE network=? AND wallet=?',(network,address)).rowcount:
                    self._add(db,event(scope(network,address),'watch','REMOVED',{},source='local-wallet-inventory',when=int(time.time())))
        return self.watches()

    def snapshots(self):
        with self.db() as db:
            return [json.loads(r[0]) for r in db.execute('SELECT payload FROM snapshots ORDER BY id')]

    def pending(self):
        with self.db() as db:
            row=db.execute('SELECT payload FROM pending WHERE singleton=1').fetchone()
            return json.loads(row[0]) if row else None

    def reserve(self,p):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT payload FROM pending WHERE singleton=1').fetchone()
            if row:
                old=json.loads(row[0]);require(old['id']==p['id'] and old['request']==p['request'],'RESOLVE_PENDING_TRANSFER_FIRST',409)
                return old
            require(db.execute('SELECT count(*) FROM events').fetchone()[0]<MAX_RECORDS,'WALLET_ARCHIVE_CAPACITY',507)
            db.execute('INSERT INTO pending VALUES(1,?)',(encode(p),))
            return p

    def update_pending(self,p,*,final=None,expected_status=None):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT payload FROM pending WHERE singleton=1').fetchone()
            require(row is not None,'NO_PENDING_TRANSFER',409)
            old=json.loads(row[0])
            require(old['id']==p['id'] and old['request']==p['request'],'PENDING_TRANSFER_CHANGED',409)
            if expected_status is not None: require(old['status']==expected_status,'PENDING_TRANSFER_CHANGED',409)
            if old.get('hash'):
                require(old['hash']==p.get('hash'),'PENDING_HASH_CONFLICT',409)
            if final:
                if self._add(db,final,final=True): self._invalidate_receipt_balances(db,final)
                db.execute('DELETE FROM pending WHERE singleton=1')
            else:
                db.execute('UPDATE pending SET payload=? WHERE singleton=1',(encode(p),))

    def history(self,filters,limit=50,cursor='',export=False):
        f=validate_filters(filters)
        require(type(limit) is int and 1<=limit<=100,'INVALID_HISTORY_LIMIT')
        require(isinstance(cursor,str) and len(cursor)<=512,'INVALID_HISTORY_CURSOR')
        with self.db() as db:
            db.execute('BEGIN')
            maximum=db.execute('SELECT coalesce(max(seq),0) FROM events').fetchone()[0]
            boundary=None
            if cursor:
                try:
                    c=json.loads(base64.urlsafe_b64decode(cursor+'==='))
                    require(type(c) is list and len(c)==4 and c[0]==digest(f) and type(c[1]) is int and 0<=c[1]<=maximum and type(c[2]) is int and isinstance(c[3],str),'INVALID_HISTORY_CURSOR')
                    maximum=c[1];boundary=(c[2],c[3])
                    require(db.execute('SELECT 1 FROM events WHERE id=? AND seq<=?',(c[3],maximum)).fetchone() is not None,'INVALID_HISTORY_CURSOR')
                except (ValueError,TypeError,UnicodeError):
                    raise WalletBackendError('INVALID_HISTORY_CURSOR') from None
            records=[json.loads(r[0]) for r in db.execute('SELECT payload FROM events WHERE seq<=?',(maximum,))]
        records=[r for r in records if matches(r,f)]
        def key(r): return (r['time'] if r['time'] is not None else -1,r['id'])
        records.sort(key=key,reverse=True)
        total=len(records)
        counts={k:sum(r['type']==k for r in records) for k in sorted({r['type'] for r in records})}
        if boundary is not None:
            records=[r for r in records if key(r)<boundary]
        cap=MAX_EXPORT if export else limit
        page=[];size=0
        for r in records[:cap]:
            size+=len(json.dumps(r,ensure_ascii=False,indent=2).encode())+300
            if size>1400000: break
            page.append(r)
        next_cursor=''
        if len(records)>len(page):
            next_cursor=base64.urlsafe_b64encode(encode([digest(f),maximum,*key(page[-1])]).encode()).decode().rstrip('=')
        return {'records':page,'total':total,'counts':counts,'next_cursor':next_cursor,'filters':f,'coverage':'OBSERVED_ONLY','native_history':'SUBMITTED_RECEIPTS_ONLY','truncated':bool(next_cursor)}


def validate_filters(f):
    require(type(f) is dict and set(f)<={'network','wallet','target','type','status','search','from','to'},'INVALID_HISTORY_FILTER')
    for k,v in f.items():
        if k in ('from','to'):
            require(type(v) is int and v>=0,'INVALID_HISTORY_FILTER')
        else:
            require(isinstance(v,str) and len(v)<=256,'INVALID_HISTORY_FILTER')
    if 'wallet' in f: wallet(f['wallet'])
    require(f.get('from',0)<=f.get('to',2**63-1),'INVALID_HISTORY_FILTER')
    return f


def matches(r,f):
    for k in ('network','wallet','target'):
        if k in f and r['scope'].get(k)!=f[k]: return False
    for k in ('type','status'):
        if k in f and r[k]!=f[k]: return False
    if 'from' in f and (r['time'] is None or r['time']<f['from']): return False
    if 'to' in f and (r['time'] is None or r['time']>f['to']): return False
    return 'search' not in f or f['search'].casefold() in encode(r).casefold()


def store_for(handler):
    # Set only after successful body-bound gateway assertion verification.
    root=getattr(handler,'mc_wallet_owner_root',None)
    require(root is not None,'WALLET_GATEWAY_AUTH_REQUIRED',401)
    return Store(root)


def optional_store(handler):
    return store_for(handler) if getattr(handler,'mc_wallet_owner_root',None) is not None else None


def verified_view(view,s):
    from main_computer.hub_credit_indexer import wallet_account_id
    if not (isinstance(view,dict) and view.get('ok') is True and bool(s['cluster_id']) and bool(s['chain_id']) and
            all(view.get(k)==v for k,v in [('wallet_address',s['wallet']),('cluster_id',s['cluster_id']),('chain_id',s['chain_id']),('account_id',wallet_account_id(s['wallet']))])): return False
    if not isinstance(view.get('balance'),dict) or not all(isinstance(view.get(k,[]),list) for k in ('transactions','bridge_deposits')): return False
    try:
        for k in BALANCES: units(view['balance'][k])
    except (KeyError,WalletBackendError): return False
    return True


def observe_result(store,data,result,org=False):
    if not isinstance(result,dict): return
    if org:
        target='local-org' if data['target']=='local' else 'org:'+data['address']+':'+data['port']
        w=result.get('wallet',result)
        b=w.get('binding') if isinstance(w,dict) else None
        if not isinstance(b,dict):
            store.invalidate_target(target,{'code':'ORG_BINDING_UNAVAILABLE'})
            store.record(event(scope('', '', target=target),'org-endpoint','PAIRING_REQUIRED' if result.get('pairingRequired') else 'UNBOUND',{},source='org-service',when=int(time.time())))
            return
        s=scope(registered_network(b),wallet(b['wallet_address']),b['hub_url'],b['cluster_id'],b['chain_id'],target)
        state=w.get('state','UNAVAILABLE')
        view=result.get('portfolio')
        if data['operation']=='inspect':
            # Inspect proves an authenticated binding, not a fresh ledger read.
            store.record(event(s,'org-endpoint','BINDING_INSPECTED',{'binding':projection(b,('revision','hub_id','account_id'))},source='org-service',when=int(time.time())))
            return
        summary={'creditState':state,'managedSigner':result.get('managedSigner') is True,'binding':projection(b,('revision','hub_id','account_id'))}
    elif data['operation']=='local-observe':
        b=result.get('binding')
        if not b:
            store.invalidate_target('local-org',{'code':result.get('state','UNAVAILABLE')});return
        s=scope(registered_network(b),wallet(b['wallet_address']),b['hub_url'],b['cluster_id'],b['chain_id'],'local-org')
        state=result.get('state','UNAVAILABLE');view=result.get('portfolio')
        summary={'creditState':state,'binding':projection(b,('revision','hub_id','account_id'))}
        if isinstance(result.get('diagnostic'),dict): summary['diagnostic']=projection(result['diagnostic'],('code','stage','http_status','endpoint'))
    elif data['operation']=='observe':
        s=scope(result['network'],wallet(result['wallet_address']),result['hub'],result.get('cluster_id',''),result.get('chain_id',''))
        state=result.get('creditState','UNAVAILABLE');view=result.get('portfolio')
        summary=projection(result,('creditState','nativeState','currency','nativeWei','escrowState','readAuthority'))
        for key,fields in [('checkpoint',('number','hash')),('escrow',('deposited','completed','rectified','withdrawn','remaining')),('diagnostic',('code','stage','http_status','endpoint','elapsed_ms','request_id'))]:
            if isinstance(result.get(key),dict): summary[key]=projection(result[key],fields)
    else: return
    if state=='CURRENT' and verified_view(view,s):
        summary['balance']=projection(view.get('balance',{}),BALANCES)
        summary['coverage']={'ledger_next_cursor':view.get('next_cursor',''),'bridge_deposit_count':view.get('bridge_deposit_count',0),'bridge_deposits_returned':len(view.get('bridge_deposits',[])),'native_history':'SUBMITTED_RECEIPTS_ONLY'}
        summary['coverage']['bridge_deposit_coverage']=view.get('bridge_deposit_coverage','HUB_REPORTED')
        summary['ledger_observed_at']=timestamp(view.get('observed_at'))
        if not org and data.get('operation')=='observe' and data.get('proof') and result.get('readAuthority')=='SIGNED_WALLET_READ':
            intent=data['proof']['intent']
            store.record(event(s,'read-authorization','READ_VERIFIED',{'expires_at':intent['expires_at'],'authority':'SIGNED_WALLET_READ'},source='hub-read',event_id=digest(['read',intent]),when=int(time.time())))
    else:
        view=None
        if state=='CURRENT': summary['creditState']='HUB_SCOPE_UNVERIFIED'
    store.observation(s,summary,view)


def public_pending(p):
    if not p: return None
    # Never return a replayable signature, read proof, admin ticket or TLS pin.
    result=projection(p,('id','kind','created_at','hash','status')) | {'scope':p['scope'],'recipient':p['recipient'],'amount_wei':p['amount_wei']}
    if p['kind']=='native': result['checkpoint']=p['request']['checkpoint']
    return result


def credit_pending(data,org=False,binding=None):
    args=data['arguments'] if org else data
    intent=args['intent'];canonical_transfer_intent(intent)
    require(int(intent['credit_wei'])<2**256,'INVALID_AMOUNT')
    if 'signature' in args: verify_transfer_signature(intent,args['signature'])
    if org:
        target='local-org' if data['target']=='local' else 'org:'+data['address']+':'+data['port']
        s=scope(registered_network(binding) if binding else '',intent['wallet_address'],hub=binding['hub_url'] if binding else '',cluster=intent['cluster_id'],chain=intent['chain_id'],target=target)
    else:
        p=profile(data['network'])
        require(intent['wallet_address']==data['wallet'] and intent['chain_id']==str(p.chain_id),'WALLET_SCOPE_MISMATCH')
        s=scope(data['network'],intent['wallet_address'],p.hub_url,intent['cluster_id'],intent['chain_id'])
    # Store the exact original request, not a reconstruction. Access is only
    # through owner-authenticated status/retry; history never serializes this.
    return {'id':digest(['credit',intent['cluster_id'],intent['chain_id'],intent['wallet_address'],intent['transfer_id']]),'kind':'credit','scope':s,'recipient':intent['recipient_wallet_address'],'amount_wei':intent['credit_wei'],'created_at':int(time.time()),'status':'UNVERIFIED','request':data,'org':org}


def capture_credit_result(store,p,result):
    if not isinstance(result,dict): return False
    args=p['request']['arguments'] if p['org'] else p['request'];intent=args['intent']
    if result.get('ok') is not True or any(result.get(k)!=v for k,v in intent.items()): return False
    status=result.get('status')
    expected=hashlib.sha256(canonical_transfer_intent(intent).encode('ascii')).hexdigest()
    if result.get('intent_digest')!=expected: return False
    if status=='confirmed' and isinstance(result.get('receipt_id'),str) and result['receipt_id']:
        disposition='CONFIRMED'
    elif status=='expired_not_found': disposition='EXPIRED_NOT_COMMITTED'
    else: return False
    evidence=projection(result,('receipt_id','transfer_id','wallet_address','recipient_wallet_address','credit_wei','confirmed_at','settlement_rail'))
    final=event(p['scope'],'transfer-receipt',disposition,evidence,source='hub-receipt',event_id=digest(['receipt',p['id'],disposition]),when=timestamp(result.get('confirmed_at')))
    # Final disposition and pending removal are one transaction.
    try: store.update_pending(p,final=final)
    except WalletBackendError as exc:
        if exc.code!='NO_PENDING_TRANSFER': raise
        store.record(final)  # concurrent duplicate or status after restart
    return True


def record_credit_status(store,data,result,org=False,binding=None):
    p=credit_pending(data,org,binding)
    old=store.pending()
    if old and old['id']==p['id']:
        # Do not replace original request with a status operation.
        require(old['org']==org and (old['request'].get('arguments') if org else old['request'].get('intent'))==(data.get('arguments') if org else data.get('intent')),'PENDING_TRANSFER_CHANGED',409)
        if org: require(all(old['request'][k]==data[k] for k in ('target','identity','address','port')),'PENDING_TRANSFER_CHANGED',409)
        else: require(old['request']['network']==data['network'],'PENDING_TRANSFER_CHANGED',409)
        capture_credit_result(store,old,result)
    elif not old:
        # Recovered old browser pending may have predated backend installation.
        if isinstance(result,dict) and result.get('status') in ('confirmed','expired_not_found'):
            capture_credit_result(store,p,result)


def review(handler,store,data):
    from main_computer.mcel_wallet_route import execute_portfolio_operation, execute_wallet_operation
    from main_computer.energy_chain import EnergyChainClient
    exact(data,('operation','source','recipient','asset','amount_wei'))
    src=data['source'];require(type(src) is dict and src.get('kind') in ('user','org'),'INVALID_TRANSFER_SOURCE')
    recipient=wallet(data['recipient']);amount=units(data['amount_wei'],True)
    asset=data['asset'];require(asset in ('native','compute-credit'),'INVALID_ASSET')
    managed=False
    if src['kind']=='user':
        exact(src,('kind','network','wallet','proof','cluster_id','chain_id'))
        p=profile(src['network']);address=wallet(src['wallet'])
        request={'operation':'observe','network':src['network'],'wallet':address,'proof':src['proof'],'before':''}
        x=execute_portfolio_operation(handler,request);observe_result(store,request,x)
        s=scope(src['network'],address,p.hub_url,x.get('cluster_id',''),x.get('chain_id',''))
        require(src['chain_id']==s['chain_id'] and (asset=='native' or src['cluster_id']==s['cluster_id']),'WALLET_SCOPE_MISMATCH',409)
    else:
        exact(src,('kind','context','wallet','cluster_id','chain_id'))
        require(asset=='compute-credit','ORG_NATIVE_SIGNER_NOT_SUPPORTED')
        address=wallet(src['wallet']);ctx=src['context'];exact(ctx,('target','identity','address','port','pin'))
        require(ctx['pin']=='','PAIR_ORG_BEFORE_REVIEW',409)
        request={**ctx,'operation':'portfolio','arguments':{'limit':50,'before':''}}
        result=execute_wallet_operation(request);observe_result(store,request,result,True)
        w=result.get('wallet',{});b=w.get('binding') or {}
        require(w.get('schema')=='main-computer.slh-org-wallet.v1' and all(b.get(k)==v for k,v in [('wallet_address',address),('cluster_id',src['cluster_id']),('chain_id',src['chain_id'])]),'ORG_BINDING_UNVERIFIED',409)
        target='local-org' if ctx['target']=='local' else 'org:'+ctx['address']+':'+ctx['port']
        s=scope(registered_network(b),address,b['hub_url'],b['cluster_id'],b['chain_id'],target)
        x={'creditState':w.get('state'),'portfolio':result.get('portfolio')};managed=result.get('managedSigner') is True
    require(recipient!=address,'SELF_TRANSFER')
    blockers=[];fee=None;fee_state='NOT_APPLICABLE';available=None;checkpoint=None;gas=None;gas_price=None
    if store.pending(): blockers.append('RESOLVE_PENDING_TRANSFER_FIRST')
    if asset=='compute-credit':
        require(amount<10**77,'INVALID_AMOUNT')
        if isinstance(x.get('portfolio'),dict) and x['portfolio'].get('credit_transfer_supported') is False:
            blockers.append('HUB_CREDIT_TRANSFER_NOT_SUPPORTED')
        if x.get('creditState')=='CURRENT' and verified_view(x.get('portfolio'),s):
            try: available=units(x['portfolio']['balance']['available_credit_wei'])
            except (WalletBackendError,KeyError,TypeError): pass
        if available is None: blockers.append('AVAILABLE_CREDITS_UNVERIFIED')
        elif amount>available: blockers.append('INSUFFICIENT_AVAILABLE_CREDITS')
        fee='0';fee_state='HUB_INTERNAL_NO_NATIVE_FEE'
    else:
        fee_state='UNAVAILABLE';checkpoint=x.get('checkpoint')
        if x.get('nativeState')=='CURRENT' and isinstance(checkpoint,dict) and HASH.fullmatch(str(checkpoint.get('hash',''))):
            try: available=units(x['nativeWei'])
            except (KeyError,WalletBackendError): pass
        if available is None: blockers.append('NATIVE_BALANCE_UNVERIFIED')
        else:
            try:
                rpc=EnergyChainClient(p.chain_rpc_url,p.chain_id,timeout_s=4)
                require(int(rpc.rpc('eth_chainId'),16)==p.chain_id,'RPC_CHAIN_MISMATCH')
                block=rpc.rpc('eth_getBlockByNumber',[checkpoint['number'],False])
                require(block and str(block.get('hash','')).lower()==checkpoint['hash'].lower(),'RPC_CHECKPOINT_MISMATCH')
                gas=int(rpc.rpc('eth_estimateGas',[{'from':address,'to':recipient,'value':hex(amount)}]),16)
                gas_price=int(rpc.rpc('eth_gasPrice'),16)
                require(0<gas<2**256 and 0<=gas_price<2**256 and gas*gas_price<2**256,'INVALID_FEE_ESTIMATE')
                fee=str(gas*gas_price);fee_state='RPC_ESTIMATE_NOT_MAXIMUM'
            except Exception:
                blockers.append('NATIVE_FEE_ESTIMATE_UNAVAILABLE')
            if amount>available or (fee is not None and amount+int(fee)>available): blockers.append('INSUFFICIENT_NATIVE_FUNDS_WITH_FEE')
    return {'scope':s,'recipient':recipient,'asset':asset,'amount_wei':str(amount),'available_wei':str(available) if available is not None else None,'fee_wei':fee,'fee_state':fee_state,'total_debit_wei':str(amount+int(fee)) if fee is not None else None,'max_estimate_wei':str(max(0,available-int(fee))) if available is not None and fee is not None else None,'gas_estimate':str(gas) if fee is not None and gas is not None else None,'gas_price_wei':str(gas_price) if fee is not None and gas_price is not None else None,'checkpoint':checkpoint,'managed_signer_available':managed,'signing_required':True,'blockers':blockers,'reviewable':not blockers,'reviewed_at':int(time.time()),'currency':x.get('currency') if asset=='native' else 'Compute Credits'}


def native_prepare(handler,store,data):
    exact(data,('operation','source','recipient','asset','amount_wei'))
    require(data['asset']=='native','INVALID_ASSET')
    r=review(handler,store,{**data,'operation':'review'})
    require(r['reviewable'],'TRANSFER_REVIEW_BLOCKED',409)
    # This records an unresolved browser submission before eth_sendTransaction.
    # It cannot invoke a signer or send a transaction.
    request={'scope':r['scope'],'recipient':r['recipient'],'amount_wei':r['amount_wei'],'checkpoint':r['checkpoint']}
    p={'id':uuid.uuid4().hex,'kind':'native','scope':r['scope'],'recipient':r['recipient'],'amount_wei':r['amount_wei'],'created_at':int(time.time()),'status':'AWAITING_BROWSER_SUBMISSION','hash':'','request':request}
    store.reserve(p)
    return public_pending(p)


def native_status(store,p,tx_hash=None):
    from main_computer.energy_chain import EnergyChainClient
    if tx_hash is not None:
        require(isinstance(tx_hash,str) and HASH.fullmatch(tx_hash),'INVALID_TRANSACTION_HASH')
        tx_hash=tx_hash.lower()
        require(not p.get('hash') or p['hash']==tx_hash,'PENDING_HASH_CONFLICT',409)
        # Persist the candidate before a network call; it is not a receipt.
        p={**p,'hash':tx_hash,'status':'UNVERIFIED'};store.update_pending(p)
    else: tx_hash=p.get('hash')
    if not tx_hash:
        p={**p,'status':'SUBMISSION_OUTCOME_UNKNOWN'};store.update_pending(p)
        return public_pending(p)
    s=p['scope'];network=profile(s['network'])
    require(network.hub_url==s['hub'] and str(network.chain_id)==s['chain_id'] and network.chain_rpc_url,'WALLET_SCOPE_MISMATCH',409)
    try:
        rpc=EnergyChainClient(network.chain_rpc_url,network.chain_id,timeout_s=4)
        require(int(rpc.rpc('eth_chainId'),16)==network.chain_id,'RPC_CHAIN_MISMATCH',409)
        cp=p['request']['checkpoint'];block=rpc.rpc('eth_getBlockByNumber',[cp['number'],False])
        require(block and str(block.get('hash','')).lower()==cp['hash'].lower(),'RPC_CHECKPOINT_MISMATCH',409)
        tx=rpc.rpc('eth_getTransactionByHash',[tx_hash])
        if not tx:
            return public_pending(p)|{'status':'UNVERIFIED','diagnostic':'TRANSACTION_NOT_OBSERVED'}
        require(str(tx.get('hash','')).lower()==tx_hash and str(tx.get('from','')).lower()==s['wallet'] and str(tx.get('to','')).lower()==p['recipient'] and int(tx['value'],16)==int(p['amount_wei']) and tx.get('input','0x')=='0x','CHAIN_TRANSACTION_MISMATCH',409)
        if tx.get('blockNumber') is not None:
            require(int(tx['blockNumber'],16)>int(cp['number'],16),'CHAIN_TRANSACTION_PREDATES_DRAFT',409)
        p={**p,'hash':tx_hash,'status':'PENDING'};store.update_pending(p)
        receipt=rpc.rpc('eth_getTransactionReceipt',[tx_hash])
        if not receipt: return public_pending(p)
        require(str(receipt.get('transactionHash','')).lower()==tx_hash and receipt.get('blockHash') and receipt.get('blockNumber') and receipt.get('blockHash')==tx.get('blockHash') and receipt.get('blockNumber')==tx.get('blockNumber'),'CHAIN_RECEIPT_MISMATCH',409)
        block=rpc.rpc('eth_getBlockByNumber',[receipt['blockNumber'],False])
        require(block and block.get('hash')==receipt['blockHash'],'CHAIN_RECEIPT_NOT_CANONICAL',409)
        status=int(receipt['status'],16);require(status in (0,1),'INVALID_RECEIPT_STATUS',409)
        disposition='CONFIRMED' if status==1 else 'FAILED'
        evidence={'transaction_hash':tx_hash,'recipient':p['recipient'],'amount_wei':p['amount_wei'],'block_hash':receipt['blockHash'],'block_number':receipt['blockNumber'],'finality':'MINED_NOT_FINALIZED'}
        if 'gasUsed' in receipt and 'effectiveGasPrice' in receipt: evidence['fee_wei']=str(int(receipt['gasUsed'],16)*int(receipt['effectiveGasPrice'],16))
        final=event(s,'native-receipt',disposition,evidence,source='registry-rpc',event_id=digest(['native',s['network'],tx_hash]),when=int(block['timestamp'],16) if 'timestamp' in block else None)
        with store.db() as db:
            require(db.execute('SELECT 1 FROM events WHERE id=?',(final['id'],)).fetchone() is None,'NATIVE_RECEIPT_ALREADY_RECORDED',409)
        store.update_pending(p,final=final)
        return public_pending(p)|{'status':disposition,'receipt':final}
    except WalletBackendError: raise
    except (OSError,ValueError,KeyError,TypeError,RuntimeError):
        return public_pending(p)|{'status':'UNVERIFIED','diagnostic':'RPC_RECEIPT_UNAVAILABLE'}


def summary(store):
    rows=store.snapshots();now=int(time.time());credit={};native={};seen_credit=set();seen_native=set()
    # Explicitly scoped, observed totals only. No held/bridge/escrow additions.
    # Prefer newest observation across aliasing user/ORG rows.
    for r in sorted(rows,key=lambda r:r['observed_at'],reverse=True):
        s=r['scope'];fresh=0<=now-r['observed_at']<=120 and not r.get('superseded')
        r['freshness']='RECENT' if fresh else 'STALE'
        c=(s['cluster_id'],s['chain_id'],s['wallet'])
        if r.get('superseded'): continue
        if c[0] and c not in seen_credit and r.get('creditState')!='READ_SIGNATURE_REQUIRED':
            seen_credit.add(c)
            if fresh and r.get('creditState')=='CURRENT' and r.get('balance'):
                try: n=units(r['balance']['available_credit_wei'])
                except (WalletBackendError,KeyError): continue
                k=(c[0],c[1]);credit[k]=credit.get(k,0)+n
        nkey=(s['network'],s['wallet'])
        if r.get('nativeState') and nkey not in seen_native:
            seen_native.add(nkey)
            if fresh and r.get('nativeState')=='CURRENT' and r.get('nativeWei') is not None:
                try: n=units(r['nativeWei'])
                except WalletBackendError: continue
                k=(s['network'],s['chain_id'],r.get('currency',''));native[k]=native.get(k,0)+n
    return {'snapshots':rows,'credit_totals':[{'cluster_id':k[0],'chain_id':k[1],'available_wei':str(v)} for k,v in sorted(credit.items())], 'native_totals':[{'network':k[0],'chain_id':k[1],'currency':k[2],'balance_wei':str(v)} for k,v in sorted(native.items())],'pending':public_pending(store.pending()),'coverage':'RECENT_OBSERVED_SCOPES_ONLY','observed_at':now}



def _connection_refused(exc):
    # urllib wraps socket failures in URLError.reason, while HubCreditReader
    # preserves the underlying exception as __cause__. Do not infer offline
    # from a 503, timeout, wrong chain, or TLS rejection alone.
    seen = set()
    while isinstance(exc, BaseException) and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, ConnectionRefusedError):
            return True
        exc = getattr(exc, 'reason', None) or exc.__cause__
    return False


def network_health(network):
    from main_computer.slh.organization_wallet import HubCreditReader
    from main_computer.slh.authority import SLHError
    from main_computer.energy_chain import EnergyChainClient
    p=profile(network);start=time.monotonic()
    result={'network':network,'hub':p.hub_url,'chain_id':str(p.chain_id),'hub_state':'UNAVAILABLE','native_state':'NOT_CONFIGURED','observed_at':int(time.time())}
    hub_refused=False
    try:
        x=HubCreditReader(p.hub_url).request('GET','/api/hub/v1/credits/wallet-scope')
        if x.get('chain_id')==str(p.chain_id) and isinstance(x.get('cluster_id'),str) and x['cluster_id']:
            result.update(hub_state='SCOPE_VERIFIED',cluster_id=x['cluster_id'])
            if x.get('credit_transfer_supported') is False: result['credit_transfer_supported']=False
        else: result['hub_state']='HUB_SCOPE_UNVERIFIED'
    except SLHError as exc:
        hub_refused=_connection_refused(exc)
        result['hub_error']={'code':exc.code,'http_status':getattr(exc,'upstream_status',exc.status),'endpoint':'/api/hub/v1/credits/wallet-scope'}
    result['hub_elapsed_ms']=int((time.monotonic()-start)*1000)
    if p.chain_rpc_url:
        start=time.monotonic()
        try:
            rpc=EnergyChainClient(p.chain_rpc_url,p.chain_id,timeout_s=4)
            require(int(rpc.rpc('eth_chainId'),16)==p.chain_id,'RPC_CHAIN_MISMATCH')
            block=rpc.rpc('eth_getBlockByNumber',['latest',False])
            require(isinstance(block,dict) and HASH.fullmatch(str(block.get('hash',''))),'RPC_CHECKPOINT_UNVERIFIED')
            result.update(native_state='CHAIN_VERIFIED',checkpoint=projection(block,('number','hash')))
        except Exception as exc:
            result['native_state']='RPC_UNAVAILABLE_OR_WRONG_CHAIN'
            if _connection_refused(exc):
                result['native_error']='CONNECTION_REFUSED'
                if network=='test' and hub_refused:
                    result['network_state']='NOT_RUNNING'
        result['native_elapsed_ms']=int((time.monotonic()-start)*1000)
    return result

def execute(handler,store,data):
    from main_computer.mcel_wallet_route import execute_portfolio_operation, execute_wallet_operation
    require(type(data) is dict and isinstance(data.get('operation'),str))
    op=data['operation']
    if op=='summary':
        exact(data,('operation',));return summary(store)
    if op=='inventory':
        exact(data,('operation',));return execute_portfolio_operation(handler,{'operation':'inventory'})|{'watches':store.watches(),'pending':public_pending(store.pending())}
    if op in ('watch-add','watch-remove'):
        exact(data,('operation','network','wallet'));return {'watches':store.watch(data['network'],data['wallet'],op=='watch-add')}
    if op=='organization':
        exact(data,('operation',))
        inventory=execute_portfolio_operation(handler,{'operation':'inventory'})
        return {'localOrg':inventory['localOrg'],'orgTargets':inventory['orgTargets'],'snapshots':[r for r in summary(store)['snapshots'] if r['scope']['target']!='user'],'diagnostics':store.history({'type':'org-endpoint'},limit=50)['records'],'coverage':'OBSERVED_ONLY'}
    if op=='network-health':
        exact(data,('operation','network'))
        result=network_health(data['network'])
        store.record(event(scope(result['network'],'',result['hub'],result.get('cluster_id',''),result['chain_id']),'network-health',result['hub_state'],result,source='registry-probe',when=result['observed_at']))
        return result
    if op=='detail':
        exact(data,('operation','scope_id'));require(isinstance(data['scope_id'],str))
        r=next((r for r in store.snapshots() if r['id']==data['scope_id']),None)
        require(r is not None,'WALLET_OBSERVATION_NOT_FOUND',404)
        return {'snapshot':r,'freshness':'RECENT' if 0<=int(time.time())-r['observed_at']<=120 and not r.get('superseded') else 'STALE'}
    if op in ('history','history-export'):
        exact(data,('operation','filters','limit','cursor'))
        result=store.history(data['filters'],data['limit'],data['cursor'],export=op=='history-export')
        if op=='history-export': result['format']='json';result['exported_at']=int(time.time())
        return result
    if op=='record':
        exact(data,('operation','id'));require(isinstance(data['id'],str))
        with store.db() as db: row=db.execute('SELECT payload FROM events WHERE id=?',(data['id'],)).fetchone()
        require(row is not None,'WALLET_RECORD_NOT_FOUND',404);return json.loads(row[0])
    if op=='review': return review(handler,store,data)
    if op=='native-prepare': return native_prepare(handler,store,data)
    if op=='pending':
        exact(data,('operation',));return {'pending':public_pending(store.pending())}
    if op=='native-reject':
        exact(data,('operation','id','provider_code','confirmed'))
        p=store.pending()
        require(p and p['id']==data['id'] and p['kind']=='native' and not p.get('hash') and p['status']=='AWAITING_BROWSER_SUBMISSION' and type(data['provider_code']) is int and data['provider_code']==4001 and data['confirmed'] is True,'NATIVE_REJECTION_NOT_ADMITTED',409)
        # Only the browser's immediate explicit provider rejection can be
        # recorded here. This is client-reported evidence, not chain proof.
        final=event(p['scope'],'native-submission','CANCELLED_CLIENT_REPORTED',{'provider_code':4001,'amount_wei':p['amount_wei'],'recipient':p['recipient']},source='browser-provider-report',when=int(time.time()))
        store.update_pending(p,final=final,expected_status='AWAITING_BROWSER_SUBMISSION')
        return {'pending':None,'status':'CANCELLED_CLIENT_REPORTED'}
    if op in ('native-attach','native-status','credit-status','credit-retry'):
        exact(data,('operation','id','hash') if op=='native-attach' else ('operation','id','confirmed') if op=='credit-retry' else ('operation','id'))
        if op=='credit-retry': require(data['confirmed'] is True,'EXPLICIT_RETRY_CONFIRMATION_REQUIRED',409)
        p=store.pending();require(p and p['id']==data['id'],'NO_MATCHING_PENDING_TRANSFER',409)
        if op.startswith('native-'):
            require(p['kind']=='native','PENDING_KIND_MISMATCH',409)
            return native_status(store,p,data.get('hash'))
        require(p['kind']=='credit','PENDING_KIND_MISMATCH',409)
        request=p['request'];retry=op=='credit-retry'
        if p['org']:
            name=request['operation'];name=name.removesuffix('-status')+('' if retry else '-status')
            result=execute_wallet_operation({**request,'operation':name,'pin':''})
        else:
            result=execute_portfolio_operation(handler,{**request,'operation':'send' if retry else 'transfer-status'})
        final=capture_credit_result(store,p,result)
        return {'pending':public_pending(store.pending()),'receipt':projection(result,('status','receipt_id','transfer_id','confirmed_at')) if final else None,'status':result.get('status','UNVERIFIED') if final else 'UNVERIFIED'}
    raise WalletBackendError('WALLET_OPERATION_NOT_ADMITTED',400)


def handle(handler):
    import ipaddress
    from main_computer.slh.authority import SLHError
    from main_computer.mcel_slh_first_run import FirstRunError
    from main_computer.mcel_slh_worker_bridge import WorkerBridgeError
    from main_computer.mcel_slh_network_client import NetworkConnectionError
    request_id=uuid.uuid4().hex
    try:
        host=handler.headers.get('Host','').lower();port=int(handler.server.server_address[1])
        require(ipaddress.ip_address(handler.client_address[0]).is_loopback and host in (f'127.0.0.1:{port}',f'localhost:{port}') and handler.headers.get('Origin') in ('http://'+host,'https://'+host) and handler.headers.get('Sec-Fetch-Site','same-origin')=='same-origin' and handler.headers.get('X-MCEL-Wallet-Operation')=='backend' and handler.headers.get('Content-Type','').split(';')[0].strip()=='application/json','LOCAL_ORIGIN_REQUIRED',403)
        require(getattr(handler,'mc_wallet_owner_root',None) is not None,'WALLET_GATEWAY_AUTH_REQUIRED',401)
        length=int(handler.headers.get('Content-Length','-1'));require(2<=length<=8192)
        data=json.loads(handler.rfile.read(length));result=execute(handler,store_for(handler),data)
        handler._send_json({'ok':True,'schema':SCHEMA,'request_id':request_id,'result':result})
    except (WalletBackendError,SLHError,FirstRunError,WorkerBridgeError,NetworkConnectionError) as exc:
        handler._send_json({'error':{'code':exc.code,'request_id':request_id,'stage':getattr(exc,'wallet_stage','wallet-backend'),'http_status':exc.status}},exc.status)
    except (ValueError,TypeError,KeyError,UnicodeError):
        handler._send_json({'error':{'code':'INVALID_WALLET_REQUEST','request_id':request_id,'stage':'wallet-backend'}},400)
    except (OSError,sqlite3.Error):
        handler._send_json({'error':{'code':'WALLET_STORAGE_UNAVAILABLE','request_id':request_id,'stage':'wallet-storage'}},503)
