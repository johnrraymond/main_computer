"""Real frontend witnesses for two distinct interactive sessions in the core lifecycle run."""
import json
import uuid
import psutil


class InteractiveWitnesses:
    def __init__(self, api, ids, evidence):
        self.api, self.ids, self.evidence = api, ids, evidence
        self.sessions = {}

    def identity(self, sid):
        r = self.api('pty-read', session_id=sid, cursor=0)
        p = psutil.Process(int(r['pid']))
        if not p.is_running(): raise AssertionError('PTY process dead')
        return {'pid':p.pid,'created':p.create_time(),'generation':r['generation']}

    def connect(self, page, sid):
        page.locator('[data-mcel-terminal-select='+json.dumps(sid)+']').click(timeout=60000)
        host = '[data-mcel-terminal-session='+json.dumps(sid)+']'
        page.locator(host+' .mcel-terminal-status').get_by_text('Interactive terminal connected',exact=True).wait_for(timeout=60000)
        return host

    def probe(self, page, sid, token, seed=False):
        host=self.connect(page,sid)
        fresh=uuid.uuid4().hex[:12]
        marker='MCPTY:'+token+':'+fresh
        command=("$global:MCELMixed='"+token+"'; " if seed else '')+"Write-Output ('MCPTY:'+$global:MCELMixed+':'+ '"+fresh+"')"
        field=page.locator(host+' .xterm-helper-textarea');field.focus();field.press_sequentially(command);field.press('Enter')
        # Fresh challenge cannot occur in typed input or old scrollback.
        page.wait_for_function('''({host,marker})=>{const h=document.querySelector(host);return h && window.McelTerminalSurfaceElement?.getRenderedText(h).includes(marker)}''',arg={'host':host,'marker':marker},timeout=60000)
        return self.identity(sid)

    def seed(self, page, reload_page):
        for _ in range(2):
            token=uuid.uuid4().hex[:16]
            sid=self.api('create',mode='interactive',label='Mixed smoke '+token)['session']['id']
            self.ids.append(sid)
            reload_page()
            self.sessions[sid]=(token,self.probe(page,sid,token,True))
        if len({v[1]['pid'] for v in self.sessions.values()})!=2:raise AssertionError('ConPTY processes shared')
        self.evidence['seed']={sid:v[1] for sid,v in self.sessions.items()}

    def verify(self,page,lane,command_pids):
        if len(self.sessions)!=2:raise AssertionError('two ConPTY witnesses required')
        evidence=self.evidence.setdefault(lane,{})
        failures=[]
        for sid,(token,old) in self.sessions.items():
            try:
                now=self.probe(page,sid,token)
                evidence[sid]=dict(now,status='PASS')
                if now!=old:raise AssertionError('ConPTY identity changed')
                if now['pid'] in command_pids:raise AssertionError('command and PTY share process')
            except Exception as exc:
                evidence.setdefault(sid,{}).update(status='FAIL',reason=str(exc)[:500])
                failures.append(sid+': '+str(exc)[:250])
        if failures:raise AssertionError('; '.join(failures))
