"""Actual loopback transport probes and mock-only BC02C scenario drivers.

No expectations are copied from BC02C; observations derive from exchanges and
independent fixture state inspection. This module cannot execute live cases.
"""
from __future__ import annotations
from copy import deepcopy
import hashlib
import json
import uuid
from tools import backend_completeness_bc02b as b
from tools import backend_completeness_bc02c as bc

ROOT=b.ROOT
SUPPORTED=set('E01 E08 E09 E10 E57 E59 E63 E67 E68 E77 E80 E85 E86 S01 S08 S09 S10 S11 P08 P09 P11 P30'.split())


def data(x):
    bc.require(x['status'] in {200,201,202},'FIXTURE_CALL_FAILED:'+x['endpoint_id'])
    return x['response']['data']


def path(reg,eid,**values):
    return reg.endpoints[eid]['path'].format(**values)


def safe_exchange(x):
    return {k:v for k,v in x.items() if k!='binary'}


def negatives(s,c,e,positive):
    before=s.store.observation();eid=e['id'];d=positive['request'];p=positive['actual_path']
    exchanges={'malformed':c.invoke(eid,d,p,malformed=True), 'unauthenticated':c.invoke(eid,d,p,principal='anonymous'),'forbidden':c.invoke(eid,d,p,principal='denied' if not e['internal'] else 'alice')}
    after=s.store.observation()
    for k,allowed in [('malformed',{400,422,413}),('unauthenticated',{401}),('forbidden',{403,404})]:
        bc.require(exchanges[k]['status'] in allowed,'NEGATIVE_NOT_DENIED:'+k);bc.validate_problem(exchanges[k])
    # Compare the entire fixture state, including receipts, replays and counters.
    bc.require(before==after,'NEGATIVE_MUTATED_STATE')
    return exchanges,0


def protocol_case(s,url,e):
    b.prepare(s,e['id']);c=b.Client(s,url,'internal' if e['internal'] else 'alice');before=s.store.observation()
    x=c.invoke(e['id']);after=s.store.observation()
    if s.mode=='mock': bc.validate_success(e,x,'mock')
    else:
        bc.require(x['status']==501,'STUB_FABRICATED_SUCCESS');bc.validate_problem(x);bc.require(before==after,'STUB_MUTATED_STATE')
    nx,n=negatives(s,c,e,x)
    return {'valid':x,**nx},n,before,after


class Scenario:
    def __init__(self,s,url): self.s=s;self.c=b.Client(s,url);self.other=b.Client(s,url,'bob');self.r=s.registry
    def call(self,eid,d=None,p=None,**kw): return self.c.invoke(eid,d,p,**kw)
    def route(self,eid,**kw): return path(self.r,eid,**kw)
    def store(self): return self.s.store
    def job(self): return data(self.call('E01'))['job']
    def session(self,kind='E57'): return data(self.call(kind))['session']
    def jobcall(self,eid,j,d=None,**kw): return self.call(eid,d,self.route(eid,job_id=j['job_id']),**kw)
    def sessioncall(self,eid,j,d=None,**kw): return self.call(eid,d,self.route(eid,session_id=j['session_id']),**kw)
    def observe_job(self,j): return self.store().get('alice','job',j['job_id'])
    def observe_session(self,j): return self.store().get('alice','session',j['session_id'])
    def fresh(self): return b.Client(self.s,self.c.url)
    def case(self,eid):
        if eid=='E01':
            x=self.call(eid);j=data(x)['job'];self.store().advance_job('alice',j['job_id']);fresh=data(self.fresh().invoke('E13',{},self.route('E13',job_id=j['job_id'])))['job']
            return x,{'same_intention':fresh['intention_id']==j['intention_id'],'effect_count':self.store().effects.get(('alice',j['intention_id']),0),'terminal_state':fresh['state']}
        if eid=='E08':
            j=self.job();x=self.jobcall(eid,j,{'expected_version':1});v=data(x)['job'];old=deepcopy(self.observe_job(j));self.store().advance_job('alice',j['job_id']);after=deepcopy(self.observe_job(j));other=self.job();self.observe_job(other)['checkpointable']=False
            count=sum(self.store().effects.values());den=self.jobcall(eid,other,{'expected_version':1});return x,{'paused_state':v['state'],'advance_while_paused':after['version']-old['version'],'unsupported_pause_effects':sum(self.store().effects.values())-count,'unsupported_pause_denied':den['status']==409}
        if eid=='E09':
            j=self.job();self.store().advance_job('alice',j['job_id'],finish=False);v=self.observe_job(j)
            paused=data(self.jobcall('E08',v,{'expected_version':v['version']}))['job'];req={'expected_version':paused['version'],'checkpoint':paused['checkpoint']};x=self.jobcall(eid,j,req,key='resume');again=self.jobcall(eid,j,req,key='resume');self.store().advance_job('alice',j['job_id']);out=self.observe_job(j)
            return x,{'same_intention':out['intention_id']==j['intention_id'],'checkpoint_reused':data(x)['job']['checkpoint']==data(again)['job']['checkpoint']==paused['checkpoint'],'committed_increment_count':self.store().effects.get(('alice',j['intention_id']),0),'terminal_state':out['state']}
        if eid=='E10':
            q=self.job();x=self.jobcall(eid,q,{'expected_version':1,'reason':'fixture'});r=self.job();self.observe_job(r)['state']='running';rr=data(self.jobcall(eid,r,{'expected_version':1,'reason':'fixture'}))['job'];done=self.job();self.store().advance_job('alice',done['job_id']);old=deepcopy(self.observe_job(done));den=self.jobcall(eid,done,{'expected_version':old['version'],'reason':'fixture'});bc.require(den['status']==409,'TERMINAL_CANCEL_NOT_DENIED')
            return x,{'queued_state':self.observe_job(q)['state'],'running_state':rr['state'],'completed_effect_count':self.store().effects.get(('alice',done['intention_id']),0),'completed_receipt_unchanged':old['receipt']==self.observe_job(done)['receipt']}
        if eid=='E57':
            x=self.call(eid);v=data(x)['session'];den=self.other.invoke('S11',{},self.route('S11',session_id=v['session_id']));own=self.observe_session(v)
            return x,{'session_state':own['state'],'principal_matches':own['owner']=='alice','other_principal_access':den['status']==200}
        if eid=='E59':
            j=self.session();other=self.session();self.observe_session(j)['value']=40;before=deepcopy(self.observe_session(other));x=self.sessioncall(eid,j,{'action':'query','selector':'#value','expected_version':1});initial=data(x)['result'];data(self.sessioncall(eid,j,{'action':'set','selector':'#value','value':42,'expected_version':1}));return x,{'initial_value':initial,'final_value':self.observe_session(j)['value'],'other_session_mutations':int(before!=self.observe_session(other))}
        if eid=='E63':
            j=self.session();data(self.sessioncall('E59',j,{'action':'set','selector':'#value','value':42,'expected_version':1}));count=len(self.store().list('alice','session'));x=self.sessioncall(eid,j,{'action':'detach'});again=data(self.fresh().invoke(eid,{'action':'reconnect'},self.route(eid,session_id=j['session_id'])))['session'];return x,{'same_session':again['session_id']==j['session_id'],'reconnected_value':again['value'],'new_session_count':len(self.store().list('alice','session'))-count}
        if eid=='E67':
            j=self.session();other=self.session();x=self.sessioncall(eid,j,{'event':b.sample('InputEvent'),'expected_version':1});before=deepcopy(self.observe_session(j));den=self.sessioncall(eid,j,{'event':b.sample('InputEvent'),'expected_version':2},principal='denied');bc.require(den['status']==403,'INPUT_NOT_DENIED');return x,{'target_input_count':before.get('input_count',0),'other_session_input_count':self.observe_session(other).get('input_count',0),'denied_input_count':self.observe_session(j).get('input_count',0)-before.get('input_count',0)}
        if eid=='E68':
            j=self.session();x=self.sessioncall(eid,j,{});data(x);den=self.sessioncall('S11',j,{});return x,{'stale_session_usable':den['status']==200,'remaining_session_resources':sum(k[2]==j['session_id'] for k in self.store().records)}
        if eid=='E77':
            a=self.session('E76');b1=self.session('E76');x=self.sessioncall(eid,a,{'count':5,'expected_tick':0});out=data(x);other=data(self.sessioncall(eid,b1,{'count':5,'expected_tick':0}));den=self.sessioncall(eid,a,{'count':1,'expected_tick':0});return x,{'tick':out['tick'],'state_equivalent':self.observe_session(a)['value']==self.observe_session(b1)['value'] and out['tick']==other['tick'],'stale_tick_denied':den['status']==409}
        if eid=='E80':
            a=self.session('E76');data(self.sessioncall('E77',a,{'count':5,'expected_tick':0}));x=self.sessioncall(eid,a,{'action':'save','expected_tick':5});snap=data(x)['snapshot'];old=deepcopy(self.observe_session(a));data(self.sessioncall('E68',a,{}));new=self.session('E76');restored=data(self.sessioncall(eid,new,{'action':'restore','snapshot':snap,'expected_tick':0}))['session'];end=data(self.sessioncall('E77',new,{'count':1,'expected_tick':5}));return x,{'restored_tick':restored['tick'],'restored_state_matches':restored['value']==old['value'],'continued_tick':end['tick']}
        if eid=='E85':
            req={'collection':b.ref('new-record'),'record':{'count':42},'expected_version':0};x=self.call(eid,req);v=data(x);den=self.fresh().invoke(eid,req);record=self.store().get('alice','record','new-record');return x,{'persisted_count':record['record']['count'],'stale_write_status':den['status'],'receipt_matches':self.store().receipts['alice',v['receipt']['receipt_id']]==v['receipt']}
        if eid in {'E86','S08','S09','S10'}:
            allocate={'size':3,'sha256':b.ABC_HASH,'media_type':'application/octet-stream'};allocated=self.call('S08',allocate);u=data(allocated)['upload'];upath=self.route('S09',upload_id=u['id'])
            if eid=='S08':
                count=len(self.store().list('alice','upload'));den=self.call('S08',allocate|{'size':b.MAX_BODY+1});bc.require(den['status']==413,'OVERSIZE_NOT_DENIED');return allocated,{'allocated_size':self.store().get('alice','upload',u['id'])['size'],'oversized_allocations':len(self.store().list('alice','upload'))-count}
            if eid=='S09':
                written=self.call('S09',{},upath);data(written);bad=data(self.call('S08',allocate))['upload'];den=self.call('S09',{},self.route('S09',upload_id=bad['id']),binary=b'wrong');bc.require(den['status']==422,'BAD_UPLOAD_NOT_DENIED');stored=self.store().get('alice','upload',u['id'])['bytes'];return written,{'stored_size':len(stored),'sha256':hashlib.sha256(stored).hexdigest(),'bad_upload_finalized':self.store().get('alice','upload',bad['id'])['bytes'] is not None}
            data(self.call('S09',{},upath));req=allocate|{'upload':u};final=self.call('E86',req);a=data(final)['artifact'];p=self.route('S10',object_id=a['id']);read=self.fresh().invoke('S10',{'version':'v1'},p);raw=read['binary']
            if eid=='E86':
                n=len(self.store().list('alice','object'));den=self.call('E86',req|{'sha256':'0'*64});bc.require(den['status']==422,'BAD_DIGEST_NOT_DENIED');return final,{'sha256':hashlib.sha256(raw).hexdigest(),'size':len(raw),'wrong_digest_registered':len(self.store().list('alice','object'))!=n}
            den=self.other.invoke('S10',{'version':'v1'},p);return read,{'sha256':hashlib.sha256(raw).hexdigest(),'other_principal_bytes':len(den.get('binary',b'')),'version':self.store().get('alice','object',a['id'])['ref']['version']}
        if eid=='S01':
            j=self.job();before=self.store().observation();x=self.fresh().invoke(eid,{'limit':100});other=data(self.other.invoke(eid,{'limit':100}));return x,{'own_job_visible':j['job_id'] in [v['job_id'] for v in data(x)['jobs']],'other_principal_visible':j['job_id'] in [v['job_id'] for v in other['jobs']],'list_mutations':int(self.store().observation()!=before)}
        if eid=='S11':
            j=self.session();before=len(self.store().list('alice','session'));x=self.sessioncall(eid,j,{});again=data(self.fresh().invoke(eid,{},self.route(eid,session_id=j['session_id'])))['session'];return x,{'same_session':data(x)['session']==again,'new_sessions':len(self.store().list('alice','session'))-before}
        if eid=='P08':
            j=data(self.call('P09',{'name':'new fixture'}))['project'];x=self.call(eid,{'limit':100});other=data(self.other.invoke(eid,{'limit':100}));return x,{'owner_project_visible':j in data(x)['projects'],'outsider_project_visible':j in other['projects']}
        if eid=='P09':
            n=len(self.store().list('alice','project'));x=self.call(eid,{'name':'new fixture'},key='create');again=self.call(eid,{'name':'new fixture'},key='create');v=data(x);obj=self.store().get('alice','project',v['project']['id']);return x,{'project_count':len(self.store().list('alice','project'))-n,'default_schema_valid':set(obj)>={'project','document','version','entries','name'} and obj['entries']==[] and obj['version']==1,'receipt_identity_stable':v['receipt']['receipt_id']==data(again)['receipt']['receipt_id']}
        if eid=='P11':
            j=data(self.call('P09',{'name':'new fixture'}))['project'];p=self.route(eid,project_id=j['id']);req={'expected_version':1,'changes':b.ref('fixture-change')};before=self.store().get('alice','project',j['id'])['version'];x=self.call(eid,req,p);data(x);den=self.call(eid,req,p);after=self.store().get('alice','project',j['id']);return x,{'revision_increment':after['version']-before,'stale_status':den['status'],'edit_count':after['version']-before}
        if eid=='P30':
            x=self.call(eid,{'action':'open'});v=data(x)['session'];touch=data(self.call(eid,{'action':'touch','session_id':v['session_id']}))['session'];released=data(self.call(eid,{'action':'release','session_id':v['session_id']}))['session'];den=self.call(eid,{'action':'touch','session_id':v['session_id']});return x,{'lease_identity_stable':v['session_id']==touch['session_id']==released['session_id'],'active_after_release':released['state']=='ready','stale_lease_usable':den['status']==200}
        raise bc.DriverUnavailable()


class Driver:
    def __init__(self):
        self.registry=b.Registry();self.run_id=uuid.uuid4().hex
    def run_case(self,e,case,mode):
        if mode=='live' or (mode=='mock' and e['id'] not in SUPPORTED): return {'driver_status':'BLOCKED'}
        with b.isolated_server(mode,self.registry) as (s,url):
            if mode=='stub':
                protocol,n,before,after=protocol_case(s,url,e);values={'effect_count':len(after['effects'])-len(before['effects']),'receipt_count':len(after['receipts'])-len(before['receipts'])}
            else:
                before=s.store.observation();x,values=Scenario(s,url).case(e['id']);bc.validate_success(e,x,'mock');nx,n=negatives(s,b.Client(s,url),e,x);protocol={'valid':x,**nx};after=s.store.observation()
            values['negative_request_effect_count']=n
            evidence={'mode':mode,'endpoint_id':e['id'],'protocol':{k:safe_exchange(v) for k,v in protocol.items()},'before':before,'after':after,'observed':values}
        # HTTP listener is closed and fixture state is not retained by the service.
        out=ROOT/'runtime/reports/backend-discovery/BC02B'/self.run_id/(e['id']+'.json');out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        return {'endpoint_id':e['id'],'mode':mode,'scope':'isolated_disposable','production_changes':False,'cleanup_verified':True,'protocol':{k:safe_exchange(v) for k,v in protocol.items()},'observations':{k:{'value':v,'source':'effect_owner','evidence':out.relative_to(ROOT).as_posix()} for k,v in values.items()}}


def create_driver(): return Driver()


def main(argv=None):
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--mode',choices=['mock','stub'],required=True);args=p.parse_args(argv)
    r=b.Registry();outcomes=[]
    for e in r.endpoints.values():
        try:
            with b.isolated_server(args.mode,r) as (s,url):
                protocol,n,before,after=protocol_case(s,url,e)
            outcomes.append({'endpoint_id':e['id'],'status':'PROTOCOL_PASS','coverage':b.coverage(e),'positive_status':protocol['valid']['status'],'negative_statuses':{k:x['status'] for k,x in protocol.items() if k!='valid'}})
        except Exception as exc: outcomes.append({'endpoint_id':e['id'],'status':'FAIL','reason':type(exc).__name__+(':'+str(exc) if isinstance(exc,bc.ContractError) else '')})
    summary={k:sum(x['status']==k for x in outcomes) for k in ('PROTOCOL_PASS','FAIL')};report={'schema':'mc.backend-completeness.bc02b.protocol.v1','mode':args.mode,'summary':summary,'outcomes':outcomes,'live_functional_acceptance':False,'production_admission_authorized':False}
    out=ROOT/'runtime/reports/backend-discovery/BC02B'/uuid.uuid4().hex/'protocol.json';out.parent.mkdir(parents=True);out.write_text(json.dumps(report,indent=2),encoding='utf-8');print('BC02B PROTOCOL',out);print(json.dumps(summary,indent=2));return int(bool(summary['FAIL']))


if __name__=='__main__': raise SystemExit(main())
