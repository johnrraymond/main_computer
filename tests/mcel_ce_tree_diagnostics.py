"""Test-only Chromium telemetry for the native Code Editor responsiveness gate."""
from collections import defaultdict
import json
import time
from pathlib import Path


def dump(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=True), encoding='utf-8')
    temporary.replace(path)


METRICS = ('TaskDuration', 'ScriptDuration', 'LayoutDuration', 'RecalcStyleDuration',
           'LayoutCount', 'RecalcStyleCount', 'TaskOtherDuration', 'V8CompileDuration')


class ProbeTelemetry:
    def __init__(self, page, directory, detailed=False):
        self.page = page
        self.directory = Path(directory)
        self.detailed = detailed
        self.cdp = None
        self.before = {}
        self.errors = []
        self.tracing = self.profiling = False
        self.complete = []

    def attempt(self, label, fn, default=None):
        try:
            return fn()
        except Exception as error:
            message = f'{label}: {type(error).__name__}: {error}'
            self.errors.append(message)
            print('TREE DIAG telemetry error='+message, flush=True)
            return default

    def metrics(self):
        return {item['name']: item['value'] for item in self.cdp.send('Performance.getMetrics')['metrics']}

    def start(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        # The primary run does not enable trace or CPU sampling. Both are
        # expensive and can change the very latency being certified.
        self.cdp = self.attempt('CDP attach', lambda: self.page.context.new_cdp_session(self.page))
        if self.cdp:
            self.attempt('Performance.enable', lambda: self.cdp.send('Performance.enable'))
            self.before = self.attempt('initial metrics', self.metrics, {})
        if self.detailed:
            self.attempt('long-frame observer', lambda: self.page.evaluate('''() => {
                const data=window.__ce4Frames={entries:[],supported:PerformanceObserver.supportedEntryTypes||[]};
                for(const type of ['long-animation-frame','longtask']){
                  if(!data.supported.includes(type))continue;
                  const collect=list=>{for(const e of list) data.entries.push({...e.toJSON(),scripts:e.scripts?.map(s=>s.toJSON())||[]});};
                  const o=new PerformanceObserver(list=>collect(list.getEntries()));o.observe({type,buffered:false});
                  (data.observers??=[]).push({o,collect});
                }
              }'''))
            if self.cdp:
                def begin_trace():
                    self.cdp.on('Tracing.tracingComplete', lambda event:self.complete.append(event))
                    self.cdp.send('Tracing.start', {'categories':'devtools.timeline,blink.user_timing,toplevel,disabled-by-default-devtools.timeline', 'transferMode':'ReturnAsStream'})
                    self.tracing=True
                self.attempt('trace start', begin_trace)
                def begin_cpu():
                    self.cdp.send('Profiler.enable')
                    self.cdp.send('Profiler.setSamplingInterval', {'interval':1000})
                    self.cdp.send('Profiler.start');self.profiling=True
                self.attempt('CPU profile start', begin_cpu)

    def collect_trace(self):
        self.cdp.send('Tracing.end')
        deadline=time.monotonic()+15
        while not self.complete and time.monotonic()<deadline:
            self.page.wait_for_timeout(50)
        if not self.complete or not self.complete[0].get('stream'):
            raise RuntimeError('Trace did not return a stream')
        stream=self.complete[0]['stream']; path=self.directory/'trace.json'
        import base64
        with path.open('wb') as out:
            while True:
                chunk=self.cdp.send('IO.read',{'handle':stream,'size':1048576})
                data=chunk.get('data','')
                out.write(base64.b64decode(data) if chunk.get('base64Encoded') else data.encode('utf-8'))
                if chunk.get('eof'):break
        self.cdp.send('IO.close',{'handle':stream})
        return summarize_trace(json.loads(path.read_text(encoding='utf-8')))

    def finish(self, observed, failure=None):
        after=self.attempt('final metrics',self.metrics,{}) if self.cdp else {}
        delta={k:round((after[k]-self.before[k])*(1000 if k.endswith('Duration') else 1),2)
               for k in METRICS if k in self.before and k in after}
        report={'mode':'instrumented-replay' if self.detailed else 'primary', 'observed':observed,
                'failure':failure,'metrics_delta':delta,'metric_units':'durations ms; counts raw; metrics can overlap',
                'browser':self.attempt('browser environment',lambda:self.page.evaluate('''() => ({visibility:document.visibilityState,hidden:document.hidden,focused:document.hasFocus(),userAgent:navigator.userAgent,hardwareConcurrency:navigator.hardwareConcurrency,devicePixelRatio:devicePixelRatio,viewport:[innerWidth,innerHeight]})'''),{}),
                'errors':self.errors}
        dump(self.directory/'summary.json',report)
        print('TREE DIAG metrics='+json.dumps(delta),flush=True)
        print('TREE DIAG browser='+json.dumps(report['browser']),flush=True)
        if self.detailed:
            if self.profiling:
                def end_cpu():
                    profile=self.cdp.send('Profiler.stop')['profile']
                    dump(self.directory/'cpu-profile.json',profile)
                    return summarize_cpu(profile)
                report['cpu_top']=self.attempt('CPU profile stop',end_cpu,[])
            if self.tracing:
                report['trace_summary']=self.attempt('trace stop/read',self.collect_trace,{})
            def frames():
                # Let already queued observer callbacks run; takeRecords also
                # preserves entries not yet delivered. Outside measured loop.
                self.page.wait_for_timeout(100)
                return self.page.evaluate('''() => {const d=window.__ce4Frames;if(!d)return null;for(const {o,collect} of d.observers||[]){collect(o.takeRecords());o.disconnect();}return {entries:d.entries,supported:d.supported};}''')
            report['frames']=self.attempt('long-frame entries',frames,{})
            print('TREE DIAG cpu_top='+json.dumps(report.get('cpu_top',[])[:12]),flush=True)
            trace_summary=report.get('trace_summary') or {}
            # Full trace and complete summary are saved; only the useful
            # categories and the longest attributed callbacks go to console.
            for row in trace_summary.get('switches',[]):
                print('TREE DIAG switch_trace='+json.dumps({'switch':row['switch'],'duration_ms':row['duration_ms'],'events':{k:v for k,v in row['events'].items() if k in ('RunTask','FunctionCall','EventDispatch','UpdateLayoutTree','RecalculateStyles','Layout','Paint','RunMicrotasks')},'long_callbacks':[e for e in row['long_events'] if e['event']=='FunctionCall'][:3]}),flush=True)
            if not trace_summary.get('switches'):print('TREE DIAG trace marks='+json.dumps(trace_summary.get('marks_found',[])),flush=True)
            if self.cdp and report.get('cpu_top'):
                def source_locations():
                    self.cdp.send('Debugger.enable')
                    try:
                        sources={}
                        for row in report['cpu_top'][:15]:
                            script_id=row['script_id'];line=row['line']
                            if not script_id or script_id=='0' or line<1:continue
                            if script_id not in sources:
                                sources[script_id]=self.cdp.send('Debugger.getScriptSource',{'scriptId':script_id}).get('scriptSource','').splitlines()
                            lines=sources[script_id]
                            if line<=len(lines):row['source_excerpt']=[{'line':i+1,'text':lines[i][:300]} for i in range(max(0,line-3),min(len(lines),line+2))]
                    finally:self.cdp.send('Debugger.disable')
                    return True
                self.attempt('sampled script source locations',source_locations)
                for row in report['cpu_top'][:6]:
                    if row.get('source_excerpt'):print('TREE DIAG sampled_source='+json.dumps(row),flush=True)
            frame_data=report.get('frames') or {}
            entries=frame_data.get('entries',[])
            print('TREE DIAG long_frame_supported='+json.dumps(frame_data.get('supported',[])),flush=True)
            print('TREE DIAG longest_frames='+json.dumps(sorted(entries,key=lambda e:e.get('duration',0),reverse=True)[:5]),flush=True)
        dump(self.directory/'summary.json',report)
        print('TREE DIAG report='+str(self.directory/'summary.json'),flush=True)
        if self.cdp:self.attempt('CDP detach',self.cdp.detach)
        return report


def summarize_cpu(profile):
    nodes={n['id']:n['callFrame'] for n in profile.get('nodes',[])}
    counts=defaultdict(lambda:[0,0])
    samples=profile.get('samples',[]);deltas=profile.get('timeDeltas',[])
    for i,node in enumerate(samples):
        frame=nodes.get(node,{})
        key=(frame.get('functionName',''),frame.get('url',''),frame.get('lineNumber',-1),frame.get('columnNumber',-1),frame.get('scriptId',''))
        counts[key][0]+=1
        if i<len(deltas):counts[key][1]+=deltas[i]
    return [{'function':key[0],'url':key[1],'line':key[2]+1,'column':key[3]+1,'script_id':key[4],'samples':value[0],'sample_interval_ms':round(value[1]/1000,2)}
            for key,value in sorted(counts.items(),key=lambda kv:kv[1][0],reverse=True)[:30]]


def summarize_trace(trace):
    events=trace.get('traceEvents',[]) if isinstance(trace,dict) else trace
    marks={e['name']:e for e in events if str(e.get('name','')).startswith('CE4-switch-') and 'ts' in e}
    names=('RunTask','ThreadControllerImpl::RunTask','EventDispatch','FunctionCall','RunMicrotasks','TimerFire','FireAnimationFrame','UpdateLayoutTree','RecalculateStyles','Layout','PrePaint','Paint','Commit','Layerize','EvaluateScript','V8.Execute')
    result=[]
    for i in range(4):
        begin=marks.get(f'CE4-switch-{i}-begin');end=marks.get(f'CE4-switch-{i}-end')
        if not begin or not end:continue
        lo,hi=begin['ts'],end['ts'];thread=(begin.get('pid'),begin.get('tid'));totals=defaultdict(lambda:[0,0,0]);slow=[]
        for e in events:
            if (e.get('pid'),e.get('tid'))!=thread or e.get('ph')!='X' or e.get('name') not in names:continue
            start=e.get('ts',0);duration=e.get('dur',0);overlap=max(0,min(hi,start+duration)-max(lo,start))
            if not overlap:continue
            name=e['name'];totals[name][0]+=1;totals[name][1]+=overlap;totals[name][2]=max(totals[name][2],overlap)
            if overlap>=50000:slow.append({'event':name,'start_ms':round((start-lo)/1000,2),'overlap_ms':round(overlap/1000,2),'data':e.get('args',{}).get('data',{})})
        result.append({'switch':i,'duration_ms':round((hi-lo)/1000,2),'thread':thread,'events':{n:{'count':v[0],'inclusive_ms':round(v[1]/1000,2),'max_ms':round(v[2]/1000,2)} for n,v in sorted(totals.items(),key=lambda kv:kv[1][1],reverse=True)},'long_events':sorted(slow,key=lambda e:e['overlap_ms'],reverse=True)[:8]})
    return {'notes':'Event durations are inclusive and may overlap; not additive. CPU samples are attribution estimates, not exact elapsed time.','marks_found':sorted(marks),'switches':result}
