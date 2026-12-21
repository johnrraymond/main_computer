"""Continuous, bounded lab monitoring with a reusable dispatch loop.

The default adapter uses enrolled Ring 0 Workers and the arithmetic review/blackball
authority. The offline RAG qualification supplies a separate trusted fixture adapter.
"""
from __future__ import annotations
import concurrent.futures
import threading

MAX_MONITOR_WORKERS = 8
DEFAULT_MONITOR_WORKERS = 1
# Reserve one dispatch in four for ordinary unflagged work when available.
MAX_PRIORITY_BURST = 3


class Monitor:
    def __init__(self, manager, verifiers, *, review=None):
        self.manager=manager
        self.review=review  # optional bounded lab adapter; default remains live arithmetic review
        self.verifiers=tuple(verifiers)
        self.lock=threading.RLock()
        self.stop=threading.Event()
        self.wake=threading.Event()
        self.enabled=bool(self.verifiers)
        self.limit=len(self.verifiers)
        self.active={}
        self.reasons={}
        self.priority_burst=0
        self.recent=[]
        self.completed=0
        self.failed=0
        self.skipped=0
        self.sequence=0
        self.error=None
        self.retry=set()
        self.thread=threading.Thread(target=self._run,name='ba-ring0-monitor',daemon=True)
        self.thread.start()

    def control(self, action, concurrency=None):
        with self.lock:
            if not self.verifiers:raise ValueError('Start the lab with --ring0-worker to enable monitoring')
            if action not in ('pause','resume','configure'):raise ValueError('Unknown Monitor operation')
            if action=='configure':
                if type(concurrency) is not int or not 1<=concurrency<=len(self.verifiers):
                    raise ValueError('Concurrency must be within the enrolled Monitor bank size')
                self.limit=concurrency
            else:
                self.enabled=action=='resume'
                if self.enabled:self.retry.clear();self.error=None
            self.wake.set()
        return self.status()

    def status(self):
        campaign,queue=self.manager.monitor_queue(detailed=True)
        bans=[]
        if self.review is None and campaign:
            from tools import byzantine_agent_live as live
            bans=live.checkpoint_blackballs(self.manager.root,campaign)
        with self.lock:
            return dict(state='Unavailable' if not self.verifiers else 'Paused' if not self.enabled else 'Monitoring' if self.active else 'Idle',
                        campaign=campaign,workers=len(self.verifiers),concurrency=self.limit,
                        active=[dict(campaign=c,response=s,worker=i+1,reason=self.reasons[i]) for i,(c,s) in self.active.items()],
                        outstanding=len([x for x in queue if (campaign,x['response']) not in self.active.values()]),
                        priorities={reason:sum(x['reason']==reason and (campaign,x['response']) not in self.active.values() for x in queue) for reason in ('Reported response','Reported Worker','Routine')},
                        completed=self.completed,failed=self.failed,skipped=self.skipped,sequence=self.sequence,
                        blackballs=len(bans),recent=list(reversed(self.recent)),error=self.error,
                        requesterRing=0 if self.verifiers and self.review is None else None)

    def intelligence(self):
        """Owner-side lab inspection, deliberately absent from ordinary status."""
        if not self.verifiers or self.review is not None:
            raise ValueError('Ring 0 Monitor enrollment required')
        from tools import byzantine_agent_live as live
        with self.manager.turn:
            campaign=self.manager.active
            if not campaign:return dict(campaign=None,reporter=None,transactions=[],workers=[])
            return live.monitor_intelligence(self.manager.root,campaign)

    def _review(self,campaign,step,verifier):
        if self.review is not None:
            return self.review(campaign,step,verifier)
        from tools import byzantine_agent_live as live
        self.manager.monitor_review_checkpoint(campaign,step,verifier=verifier)
        with live.journal(self.manager.root/campaign) as db:
            origin=db.execute('SELECT initiator FROM checkpoint_review_origins WHERE step=?',(step-1,)).fetchone() if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_review_origins'").fetchone() else None
        if origin!=('monitor',):return None
        receipt=live.checkpoint_review(self.manager.root,campaign,step-1)
        return receipt

    def _run(self):
        if not self.verifiers:return
        pending={}
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(self.verifiers),thread_name_prefix='ba-monitor-worker') as pool:
            while not self.stop.is_set() or pending:
                for i,future in list(pending.items()):
                    if not future.done():continue
                    with self.lock:
                        c,s=self.active.pop(i);reason=self.reasons.pop(i);del pending[i]
                        try:
                            receipt=future.result()
                            if receipt is None:
                                # No receipt: origin was not the monitor, or an
                                # adapter returned nothing. Count it, record it,
                                # and exclude the item until resume clears the
                                # retry set -- never redispatch it in a silent
                                # spin while it stays queued.
                                self.skipped+=1;self.retry.add((c,s))
                                entry=dict(campaign=c,response=s,worker=i+1,reason=reason,verdict='skipped',error='review returned no receipt; excluded until resume')
                            else:
                                self.completed+=1
                                entry=dict(campaign=c,response=s,worker=i+1,reason=reason,verdict=receipt['verdict'],charge=receipt.get('hub',{}).get('charged_credits'))
                        except Exception as e:
                            self.failed+=1;self.error=str(e);self.retry.add((c,s))
                            entry=dict(campaign=c,response=s,worker=i+1,reason=reason,verdict='not completed',error=str(e))
                        self.sequence+=1;self.recent=(self.recent+[entry])[-100:]
                if not self.stop.is_set():
                    try:
                        c,queue=self.manager.monitor_queue(detailed=True)
                        with self.lock:
                            self.retry={k for k in self.retry if k[0]==c}
                            if self.enabled:
                                queue=[x for x in queue if (c,x['response']) not in self.active.values() and (c,x['response']) not in self.retry]
                                for i,verifier in enumerate(self.verifiers):
                                    if len(pending)>=self.limit or not queue:break
                                    if i in pending:continue
                                    index=0
                                    if self.priority_burst>=MAX_PRIORITY_BURST:
                                        index=next((j for j,x in enumerate(queue) if x['reason']=='Routine'),0)
                                    item=queue.pop(index);s=item['response'];reason=item['reason']
                                    self.priority_burst=0 if reason=='Routine' else min(MAX_PRIORITY_BURST,self.priority_burst+1)
                                    self.active[i]=(c,s);self.reasons[i]=reason;pending[i]=pool.submit(self._review,c,s,verifier)
                    except Exception as e:
                        with self.lock:self.error=str(e)
                self.wake.wait(.2);self.wake.clear()

    def close(self):
        self.stop.set();self.wake.set();self.thread.join()
