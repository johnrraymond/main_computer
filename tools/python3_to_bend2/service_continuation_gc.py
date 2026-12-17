"""Root compiler-generated continuation values across scheduler suspension.

The service backend emits a restricted, indentation-structured Bend dialect.
Only non-tail calls that can reach a channel wait or computational checkpoint need a caller root
scope. Tail calls transfer their values to the callee before it can park.
No collection is allowed while any registered service participant is running.
This is deliberately not enabled for the immutable/scalar/probe backends.
"""
from __future__ import annotations
import re

_HEADER = re.compile(r'^(?:@unsafe )?def ([\w.]+)\((.*)\) -> IO\((.+)\):$')
_BIND = re.compile(r'^(\s*)(\+?)(\w+)\s*:\s*(.+?)\s*<-\s*(.+)$')
_PARAM = re.compile(r'(?<![\w])([+]?)(\w+):\s*(String|ServiceFlow)\b')
_TOKEN = re.compile(r'(?<![\w.])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*')
_STRING = re.compile(r'"(?:\\.|[^"\\])*"')


def _tokens(s):
    return set(_TOKEN.findall(_STRING.sub('""',s).split('#',1)[0]))


# Compiler.for_stmt/while_stmt emit this reserved name and exact handle ABI.
_LOOP = re.compile(r'SOG\.loop[0-9]+$')

GC_RUNTIME = '''def Service.gc_flow_ref(flow: ServiceFlow) -> String:
  match flow:
    case SFReturn{value}:
      value
    case SFError{value}:
      value
    case _:
      ""

def Service.gc_checkpoint(roots: String) -> IO(Unit):
  do IO<Unit>:
    needed : String <- Service.raw("gc_needed","")
    Service.gc_checkpoint_decide(Service.is_end(needed),roots)

def Service.gc_checkpoint_decide(needed: Bool,roots: String) -> IO(Unit):
  match needed:
    case False{}:
      IO.pure(Unit,Unit{})
    case True{}:
      do IO<Unit>:
        ticket : String <- Service.raw("gc_park",roots)
        +pause : Chan(Unit) <- Chan.new(Unit,1)
        Service.gc_wait(ticket,pause)
        Chan.close(Unit,pause)
        IO.pure(Unit,Unit{})

@unsafe def Service.gc_wait(+ticket: String,+pause: Chan(Unit)) -> IO(Unit):
  do IO<Unit>:
    tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
    +status : String <- Service.raw("gc_resume",ticket)
    Service.gc_wait_decide(Service.is_end(status),ticket,pause)

@unsafe def Service.gc_wait_decide(pending: Bool,ticket: String,+pause: Chan(Unit)) -> IO(Unit):
  match pending:
    case True{}:
      Service.gc_wait(ticket,pause)
    case False{}:
      IO.pure(Unit,Unit{})
'''


def instrument(source: str) -> str:
    """Add root scopes around suspending calls, and rendezvous every wait.

    The only suspension sites admitted here are the four reviewed poll-loop
    forms. Any other wait is rejected rather than collecting with unknown roots.
    The caller passes a complete root list, including non-tail flow values.
    """
    lines=source.splitlines()
    blocks=[]
    for i,line in enumerate(lines):
        if line.startswith(('def ','@unsafe def ','type ')):
            blocks.append(i)
    blocks.append(len(lines))
    functions={}
    for start,end in zip(blocks,blocks[1:]):
        m=_HEADER.fullmatch(lines[start]);
        if m: functions[m[1]]=(start,end,m)
    # Transitive call graph: pure functions cannot suspend, nor do native
    # effects themselves call the scheduler. Only explicit poll waits do.
    calls={name:set().union(*(_tokens(s) for s in lines[a+1:b])) & functions.keys() for name,(a,b,_) in functions.items()}
    yielding={name for name,(a,b,_) in functions.items() if any('Chan.try_recv(' in s for s in lines[a+1:b])}
    reviewed={'SOJoin.decide':'target','SOQueue.decide':'q ++ "," ++ deadline','SOWs.poll_decide':'payload','SOAsync.poll_decide':'payload','SOFdb.wait_choose':'future','SOSignal.accept_poll_decide':'server ++ "," ++ context'}
    if yielding-reviewed.keys():raise ValueError(f'unreviewed continuation suspension: {yielding-reviewed.keys()}')
    known_spawns={'IO.spawn(Unit,SOWs.connection_task(conn))','IO.spawn(Unit,SOWs.pump(conn))','IO.spawn(Unit,SOThread.run(thread))'}
    for line in lines:
        if 'IO.spawn(' in _STRING.sub('""',line) and line.strip() not in known_spawns:
            raise ValueError('unreviewed service task spawn: '+line.strip())
    # Loop boundary handles: frame and (for for-loops) iterator.
    loops={}
    for name,(a,b,header) in functions.items():
        if not _LOOP.fullmatch(name):continue
        params=tuple(p.strip().removeprefix('+') for p in header[2].split(','))
        if header[3]!='ServiceFlow' or params not in (('frame: String',),('frame: String','it: String')):
            raise ValueError('unreviewed computational checkpoint ABI: '+name)
        loops[name]=tuple(p.split(':')[0] for p in params)
    # Reverse reachability from all reviewed suspension roots.
    callers={name:set() for name in functions}
    for name,edges in calls.items():
        for target in edges:callers[target].add(name)
    suspends=set(yielding)|set(loops)
    pending=list(suspends)
    while pending:
        for caller in callers[pending.pop()]:
            if caller not in suspends:
                suspends.add(caller);pending.append(caller)
    replacements={};inserts={};serial=0
    for name,(a,b,header) in functions.items():
        if name not in suspends:continue
        # Each lexical binding records its declaration. `+` is needed if a
        # root capture adds another use of a duplicable String or ServiceFlow.
        env={m[2]:(m[3],a) for m in _PARAM.finditer(header[2])}
        scoped=[];matches=[]
        for i in range(a+1,b):
            line=lines[i];stripped=line.strip()
            if not stripped or stripped.startswith('#'):continue
            indent=len(line)-len(line.lstrip())
            while scoped and scoped[-1][0]>indent:
                _,old=scoped.pop();env=old
            while matches and matches[-1][0]>=indent:matches.pop()
            if stripped.startswith('match '):
                value=stripped[6:].rstrip(':').strip();matches.append((indent,env.get(value,('',0))[0]))
            if stripped.startswith('case '):
                case=stripped[5:].rstrip(':');old=dict(env)
                pat=re.fullmatch(r'SF(?:Error|Return)\{(\w+)\}',case)
                if pat:env[pat[1]]=('String',-1)
                elif re.fullmatch(r'[a-z_]\w*',case) and matches and matches[-1][1]=='ServiceFlow':env[case]=('ServiceFlow',-1)
                scoped.append((indent+2,old));continue
            if stripped.startswith('do IO<'):
                scoped.append((indent+2,dict(env)));continue
            bind=_BIND.fullmatch(line)
            if 'Chan.try_recv(' in stripped:
                if name not in reviewed or not bind:raise ValueError('unreviewed channel wait')
                serial+=1;ticket=f'gcTicket{serial}';prefix=' '*indent
                # The poll arguments are exactly the handles that cross this
                # wait. Caller scopes carry the rest of the application stack.
                # Parking reads these arguments once, and retrying the poll
                # reads them again. Explicitly admit duplication in the Bend
                # declaration, just as for caller roots below. Never duplicate
                # the underlying resource: these Strings are handle tokens.
                roots = _tokens(reviewed[name])
                for v in sorted(roots):
                    if v not in env or env[v] != ('String', a):
                        raise ValueError(f'unreviewed poll root ownership: {name}:{v}')
                    base = replacements.get(a, lines[a])
                    replacements[a] = re.sub(
                        r'(?<![\w+])' + re.escape(v) + r':\s*String\b',
                        '+' + v + ': String', base, count=1)
                inserts.setdefault(i,[]).append(prefix+f'{ticket} : String <- Service.raw("gc_park",{reviewed[name]})')
                replacements[i]=prefix+f'Service.gc_wait({ticket},pause)'
                continue
            if bind:
                _,plus,var,typ,action=bind.groups()
                # Only variables used by the remainder of the enclosing do
                # block survive the call; nested branches are included.
                if _tokens(action)&suspends:
                    j=i+1
                    while j<b:
                        t=lines[j]
                        if t.strip() and not t.lstrip().startswith('#') and len(t)-len(t.lstrip())<indent:break
                        j+=1
                    used=set().union(*(_tokens(t) for t in lines[i+1:j])) if j>i+1 else set()
                    live=[v for v in env if v in used and v!=var]
                    if live:
                        serial+=1;ticket=f'gcScope{serial}';prefix=' '*indent
                        roots=[]
                        for v in live:
                            kind,decl=env[v]
                            if decl<0:raise ValueError(f'pattern-bound root needs explicit ownership: {name}:{v}')
                            roots.append(v if kind=='String' else f'Service.gc_flow_ref({v})')
                            base=replacements.get(decl,lines[decl])
                            if decl==a:
                                base=re.sub(r'(?<![\w+])'+re.escape(v)+r':\s*'+kind+r'\b','+'+v+': '+kind,base,count=1)
                            else:
                                base=re.sub(r'^(\s*)(?!\+)'+re.escape(v)+r'\s*:',r'\1+'+v+' :',base,count=1)
                            replacements[decl]=base
                        payload=' ++ "," ++ '.join(roots)
                        inserts.setdefault(i,[]).append(prefix+f'{ticket} : String <- Service.raw("gc_pin",{payload})')
                        inserts.setdefault(i+1,[]).insert(0,prefix+f'gcRelease{serial} : String <- Service.raw("gc_unpin",{ticket})')
                if typ in ('String','ServiceFlow'):env[var]=(typ,i)
    # Wrap the original loop body without changing its local lexical scope.
    for name,params in loops.items():
        a,b,header=functions[name]
        body_name=name+'.gc_body'
        args=','.join(params)
        payload=' ++ "," ++ '.join(params)
        original=replacements.get(a,lines[a])
        wrapper_params=', '.join('+'+v+': String' for v in params)
        inserts.setdefault(a,[]).extend([
            f'def {name}({wrapper_params}) -> IO(ServiceFlow):',
            '  do IO<ServiceFlow>:',
            f'    Service.gc_checkpoint({payload})',
            f'    {body_name}({args})',
            '',
        ])
        replacements[a]=original.replace('def '+name+'(', 'def '+body_name+'(',1)
    # No user code can activate the collector, and the global frame is
    # published before any module initialization or spawn.
    main=functions.get('main')
    if not main:raise ValueError('missing service main')
    a,b,_=main
    for i in range(a+1,b):
        if 'Service.raw("frame","")' in lines[i]:
            indent=len(lines[i])-len(lines[i].lstrip())
            inserts.setdefault(i+1,[]).insert(0,' '*indent+'gcEnabled : String <- Service.raw("gc_enable",frame)')
            break
    else:raise ValueError('missing service global frame')
    result=[]
    for i,line in enumerate(lines):
        result.extend(inserts.get(i,()));result.append(replacements.get(i,line))
    return '\n'.join(result)+'\n\n'+GC_RUNTIME+'\n'
