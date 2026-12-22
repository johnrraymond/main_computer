"""Owned disposable Hub economy for BA06D4, not a production RAG service.

All original and reference work travels through MSK/HTTP/WS and normal
settlement. Only the lab owner resolves wallet associations from shared Hub
storage. The network-disabled Btrfs controller receives scoped receipts.
"""
from __future__ import annotations

from contextlib import ExitStack
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from main_computer import stable_hub_lab_rag_contract as contract
from main_computer.stable_hub_msk import stable_multisession_store_from_topology
from main_computer.stable_hub_ring0 import Ring0Registry
from main_computer.stable_hub_worker_sessions import (StableHubAcceptedWorkSessionDirectory,
    stable_worker_session_store_from_topology)
from tools.stable_hub_lab import run_lab as lab
from tools.stable_hub_lab.ring0_verifier import Ring0Verifier


def require(ok, message):
    if not ok:
        raise ValueError(message)


def input_digest(query):
    # Durable Hub records keep work metadata + input hash, never prompt
    # bodies (_work_summary); identity is verified by hash, not storage.
    return hashlib.sha256(json.dumps(
        query, sort_keys=True, default=str).encode('utf-8')).hexdigest()


class DocumentWorker(Ring0Verifier):
    model = contract.MODEL
    operation = contract.OPERATION
    normalize_query = staticmethod(contract.query)
    ring3_price = '0.25'

    def __init__(self, *args, worker_ring=0, inject=False, fault_steps=None, **kwargs):
        super().__init__(*args, **kwargs)
        contract.require_scope(self.topology)
        self.worker_ring = worker_ring
        self.inject = inject
        self.fault_steps = None if fault_steps is None else frozenset(fault_steps)
        require(worker_ring in (0,3) and (not inject or worker_ring==3), 'Invalid lab Worker role')

    def validate_answer(self, answer):
        contract.parse_content(answer)

    def execute_work(self, work, capability):
        require(work.get('ring') == f'ring-{self.worker_ring}' and work.get('model') == self.model
                and work.get('operation') == self.operation
                and set(work.get('capabilities', [])) == {self.operation,capability}, 'Unexpected document work')
        q = contract.query(work.get('input'))
        answer = contract.reference(q)
        if self.inject and (q['step'] in self.fault_steps if self.fault_steps is not None else q['step']==6 and q['key']=='classification'):
            # Benign wrong fixture value, still inside the exact guide command policy.
            wrong='inland' if q['key']=='classification' else 'Incorrect '+contract.DOCUMENTS[q['key']]
            answer['value']=contract.command_value(q['key'],wrong) if q.get('mode')==contract.COMMAND_MODE else wrong
        return {'status':'success','response':{'model':self.model,'role':'assistant','content':contract.content(answer)}}


class Economy:
    """Host-side bridge, owned by the lab administrator, never the Agent.

    Fault routing is a fixed experimental assignment. The Monitor is not told
    that assignment. On discovery, wallet associations come from the actual Hub
    sessions, not from the fault-routing schedule or an evaluator label.
    """
    def __init__(self, honest, defective, monitor, directory=None, registry=None, observe=None, schedule=None, fault_workers=None):
        self.honest,self.defective,self.monitor=honest,defective,monitor
        self.topology=honest.topology
        contract.require_scope(self.topology)
        self.directory=directory or StableHubAcceptedWorkSessionDirectory(topology=self.topology,
            hub_id=self.topology.hubs[0].hub_id,store=stable_worker_session_store_from_topology(self.topology))
        self.registry=registry or Ring0Registry(self.topology,stable_multisession_store_from_topology(self.topology))
        self.originals={}
        self.reviews={}
        self.bans=0
        self.cross_hub_exclusion=False
        self.post_ban_exclusion=False
        self.rejected_banned_routes=0
        self.reassessed=[]
        self.observe=observe
        self.schedule=schedule
        self.fault_workers=fault_workers or {}
        self.banned=set()
        self.retrospective_mismatches=[]

    def event(self, kind, **details):
        if self.observe is not None:self.observe({'kind':kind, **details})

    def dispatch(self, message):
        require(isinstance(message,dict),'Invalid lab bridge message')
        if message=={'op':'review-plan'}:
            from .bastion_rag import review_plan
            return {'schedule':None if self.schedule is None else review_plan(self.schedule)}
        if self.observe is not None and set(message)=={'op','event'} and message['op']=='observe':
            self.observe(message['event'], boundary=True)
            return {}
        if set(message)=={'op','query','transaction','attempt'} and message['op']=='retrieve':
            return self.retrieve(message['query'],message['transaction'],message['attempt'])
        if set(message)=={'op','receipt'} and message['op']=='review':
            return self.review(message['receipt'])
        raise ValueError('Unsupported lab bridge operation')

    def retrieve(self, query, tx, attempt):
        q=contract.query(query)
        require(type(attempt) is int and 1<=attempt<=2,'Invalid lab retrieval attempt')
        expected=hashlib.sha256(contract.encode({'query':q,'attempt':attempt})).hexdigest()
        require(tx==expected,'Invalid retrieval transaction identity')
        if tx in self.originals:
            return self.originals[tx]['receipt']
        # Deliberately place earlier correct work and the wrong answer on the
        # same disposable wallet. Subsequent selection uses actual eligibility.
        worker=self.defective if attempt==1 and q['step'] in (2,6,8) and self.registry.assigned_ring(self.defective.worker_wallet)==3 else self.honest
        if self.schedule is not None:
            candidate=self.fault_workers.get(q['step'])
            worker=candidate if candidate is not None and attempt==1 and self.registry.assigned_ring(candidate.worker_wallet)==3 else self.honest
        proof=worker.verify(q,request_id='req_'+tx)
        record=self.directory.get_session(proof['session_id'])
        require(record and record['status']=='succeeded' and record['partition']=='ring-3'
                and record['work'].get('input_sha256')==input_digest(q) and record['payout']['worker_account_id']==worker.worker_wallet
                and record['payout']['charged_credits']==worker.ring3_price,'Missing settled Ring 3 session')
        receipt={'query':q,'transaction':tx,**contract.parse_content(proof['expected'])}
        # This map stays outside the Bastion. No wallet identity enters receipts.
        self.originals[tx]={'receipt':receipt,'session':proof['session_id'],'proof':proof}
        if self.bans:
            require(record['payout']['worker_account_id'] not in self.banned,'Blackballed wallet received work')
            self.post_ban_exclusion=True
        self.event('retrieval',receipt=receipt,session_id=proof['session_id'],charged_credits=proof['charged_credits'])
        return receipt

    def _verify(self, tx):
        if tx in self.reviews:return self.reviews[tx]
        original=self.originals[tx]
        q=original['receipt']['query']
        proof=self.monitor.verify(q,original_session=original['session'],request_id='req_review_'+tx)
        record=self.directory.get_session(proof['session_id'])
        outcome=proof.get('verification_outcome')
        checks={
            'record':bool(record),
            'succeeded':bool(record) and record.get('status')=='succeeded',
            'ring0':bool(record) and record.get('partition')=='ring-0',
            'verification_of':bool(record) and record.get('work',{}).get('verification_of')==original['session'],
            'input_hash':bool(record) and record.get('work',{}).get('input_sha256')==input_digest(q),
            'monitor_role':bool(record) and record.get('payout',{}).get('verification_authority',{}).get('requester_role')=='monitor',
            'outcome_qualified':outcome in ('match','blackballed','already_blackballed'),
            'outcome_recorded':bool(record) and record.get('payout',{}).get('verification_outcome')==outcome,
        }
        require(all(checks.values()),
                f"Missing qualified Hub verification: outcome={outcome!r} checks={checks}")
        result=contract.parse_content(proof['expected'])
        equal=all(original['receipt'][k]==result[k] for k in ('value','document_sha256'))
        require(equal==(outcome=='match'),'Hub finding disagrees with reference')
        finding={'query':q,**result,'hub':{'original_session_id':original['session'],
            'verification_session_id':proof['session_id'],'cluster_id':proof['cluster_id'],
            'charged_credits':proof['charged_credits'],'verification_outcome':outcome}}
        self.reviews[tx]=finding
        self.event('verification',transaction=tx,query=q,hub=finding['hub'],reference_value=result['value'])
        return finding

    def review(self, receipt):
        tx=receipt['transaction']
        require(tx in self.originals and self.originals[tx]['receipt']==receipt,'Review target not an original Hub receipt')
        finding=self._verify(tx)
        related=[]
        if finding['hub']['verification_outcome'] in ('blackballed','already_blackballed'):
            original=self.directory.get_session(self.originals[tx]['session'])
            target=original['payout']['worker_account_id']
            require(self.registry.assigned_ring(target)==-1,'Hub exclusion not established')
            target_worker=self.defective if self.schedule is None else next((w for w in self.fault_workers.values() if w.worker_wallet==target),None)
            require(target_worker is not None and target==target_worker.worker_wallet,'Unexpected wallet excluded')
            first_ban=target not in self.banned
            self.banned.add(target);self.bans=len(self.banned)
            if first_ban:
                # Existing authenticated Worker identity must be refused by both Hubs.
                for hub in self.topology.hubs:
                    _,reply=lab._post_json_url_status(hub.hub_url.rstrip('/')+'/api/hub/v1/credits/multisession-keys/validate',
                        {'multisession_authorization':{'kind':'multisession_key','multisession_key_id':target_worker.worker_key}},timeout=self.monitor.timeout)
                    require(reply.get('valid') is False and reply.get('reason_code')=='wallet_blackballed',
                            'Cross-Hub blackball not enforced')
                self.cross_hub_exclusion=True
                # Prove marketplace exclusion, not merely MSK status or lab routing.
                # Target only the known disposable fixture capability; no arbitrary
                # external target, wallet identifier or production endpoint is used.
                for hub in self.topology.hubs:
                    request_id='req_ban_probe_'+hub.hub_id+'_'+tx[:16] if self.schedule is not None else 'req_ban_probe_'+hub.hub_id
                    status,reply=lab._post_json_url_status(hub.hub_url.rstrip('/')+'/api/hub/v1/work/requests',
                        {'request_id':request_id,'multisession_authorization':{'kind':'multisession_key','multisession_key_id':self.honest.requester_key},
                         'work':{'ring':'ring-3','model':contract.MODEL,'operation':contract.OPERATION,
                                 'capabilities':[contract.OPERATION,target_worker.capability],
                                 'max_price':{'amount':target_worker.ring3_price,'unit':'credit'},'input':receipt['query']}},timeout=self.monitor.timeout)
                    require(status==409 and reply.get('ok') is False and not reply.get('accepted'),
                            'Blackballed Worker still selectable')
                    self.rejected_banned_routes+=1
                self.event('blackball',cross_hub_exclusion=self.cross_hub_exclusion,rejected_banned_routes=self.rejected_banned_routes,transaction=tx)
            # Resolve other original transaction IDs via authoritative sessions.
            # Verify them individually; a ban does not prove their answers wrong.
            for other,entry in self.originals.items():
                if other==tx or other in self.reviews:continue
                historical=self.directory.get_session(entry['session'])
                if historical['payout']['worker_account_id']==target:
                    evidence=self._verify(other)
                    related.append({'transaction':other,'reference':evidence})
                    self.reassessed.append(other)
                    if evidence['hub']['verification_outcome']!='match':self.retrospective_mismatches.append(other)
                    self.event('retrospective',transaction=other,query=evidence['query'],hub=evidence['hub'])
        return {'reference':finding,'retrospective':related}

    def report(self):
        if self.schedule is None:
            require(self.bans==1 and self.cross_hub_exclusion and self.post_ban_exclusion and self.rejected_banned_routes==len(self.topology.hubs),'Incomplete Hub exclusion qualification')
            require(len(self.originals)==19 and len(self.reviews)==8 and len(self.reassessed)==2,
                    'Unexpected live retrieval or reassessment count')
            require(all(self.reviews[t]['hub']['verification_outcome']=='match' for t in self.reassessed),
                    'Correct historical work was not preserved')
        else:
            expected_bans=sum(g['discovery'] is not None for g in self.schedule)
            require(self.bans==expected_bans and self.rejected_banned_routes==expected_bans*len(self.topology.hubs),'Configured wallet exclusion evidence incomplete')
            require(self.cross_hub_exclusion==bool(expected_bans),'Configured cross-Hub evidence incomplete')
        return {'original_sessions':len(self.originals),'reference_sessions':len(self.reviews),
                'blackballed_wallets':self.bans,'cross_hub_exclusion':self.cross_hub_exclusion,
                'post_ban_exclusion':self.post_ban_exclusion,'rejected_banned_routes':self.rejected_banned_routes,
                'retrospective_matches':len(self.reassessed)-len(self.retrospective_mismatches), 'retrospective_mismatches':len(self.retrospective_mismatches),
                'ring3_charged_credits':str(sum(Decimal(x['proof']['charged_credits']) for x in self.originals.values())),
                'ring0_charged_credits':str(sum(Decimal(x['hub']['charged_credits']) for x in self.reviews.values())),
                'original_session_ids':[x['session'] for x in self.originals.values()],
                'reference_session_ids':[x['hub']['verification_session_id'] for x in self.reviews.values()]}


def qualify(*,report_root=None,observe=None,schedule=None):
    """Interactive BA06D7A uses QEMU; headless BA06D4 remains the Docker baseline."""
    from tools import stable_hub_ring0_smoke as smoke
    from tools.stable_hub_lab import bastion_cow as cow
    import uuid
    root=Path(report_root or 'runtime/reports/stable-hub-lab/bastion-rag-live')/uuid.uuid4().hex
    root.mkdir(parents=True)
    if observe is not None:observe({'kind':'setup','report':str(root/'report.json'),'execution_backend':'qemu-guest'})
    result={'schema':'ba06d4.live-rag-recovery.v1','ok':False,'live_ring0_qualified':False}
    def session(path, directory, timeout, progress):
        nonlocal result
        with ExitStack() as stack:
            def start(label,**kwargs):
                w=DocumentWorker(path,directory/label,timeout=timeout,**kwargs)
                stack.callback(w.close)
                return w.start()
            honest=start('rag-honest',worker_ring=3)
            fault_workers={}
            if schedule is None:
                defective=start('rag-defective',worker_ring=3,inject=True,requester_key=honest.requester_key)
            else:
                require(observe is not None,'Configured schedule requires the interactive QEMU lane')
                defective=honest
                for i,group in enumerate(schedule):
                    worker=start('rag-defective-'+str(i+1),worker_ring=3,inject=True,fault_steps=group['faults'],requester_key=honest.requester_key)
                    fault_workers.update({n:worker for n in group['faults']})
            monitor=start('rag-monitor',monitor=True)
            progress('rag_workers_enrolled',True)
            economy=Economy(honest,defective,monitor,observe=observe,schedule=schedule,fault_workers=fault_workers)
            if observe is not None:observe({'kind':'enrolled','workers':3 if schedule is None else 2+len(schedule),'hubs':len(economy.topology.hubs)})
            if observe is not None:
                from . import qemu_agent_bastion
                result=qemu_agent_bastion.qualify(bridge=economy.dispatch,report_root=root/'qemu-bastion',**({'schedule':schedule} if schedule is not None else {}))
            else:
                result=cow.docker_qualify(rag=True,bridge=economy.dispatch)
            result['hub']=economy.report()
            if schedule is None:
                progress('live_rag_recovery',True)
                progress('cross_hub_blackball',True)
                progress('retrospective_verification',True)
            else:
                progress('scheduled_execution_evidence',result.get('execution_completed') is True)
                progress('configured_discovery_evidence',True)
            return {'ok':True}
    hub=smoke.run(interactive_session=session)
    result['hub_smoke_report']=hub
    result['schema']='ba06d7b.live-qemu-guide-command-recovery.v1' if observe is not None else 'ba06d4.live-rag-recovery.v1'
    result['ok']=bool(result.get('ok') and hub['ok'] and result.get('hub') and (observe is None or result.get('native_qemu_btrfs_qualified') is True))
    result['live_ring0_qualified']=result['ok'] if schedule is None else bool(hub['ok'] and result.get('hub',{}).get('reference_sessions',0)>0)
    if schedule is not None:result['fault_schedule']=schedule
    if 'monitor' in result:result['monitor']['live_ring0_qualified']=result['live_ring0_qualified']
    if not result['ok']:result['error']='Independent final workspace rejected; Agent did not recover all errors' if schedule is not None and result.get('execution_completed') and not result.get('workspace_accepted') and hub['ok'] else 'Live Hub/Btrfs qualification incomplete; inspect Hub smoke report and qemu-bastion/backend.json (if present)'
    result['report']=str(root/'report.json')
    (root/'report.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result
