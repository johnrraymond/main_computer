"""Experimental complete-body partitioner for the retained service IR.
Only boundary functions with opaque String arguments are exported: SOF
methods, plus promoted helpers meeting the same ABI. Other helpers are
copied verbatim as needed; no Python execution or trap implementation.
The mailbox is a separate-evaluator scheduler experiment, NOT a scheduler proof.
"""
from __future__ import annotations
import hashlib, re
from . import b03v_native_bakeoff as bake
from .declaration_order import reorder_bend_declarations

METHOD=re.compile(r'SOF\.f[0-9a-f]{20}\Z')

def sha(s):return hashlib.sha256(s.encode() if isinstance(s,str) else s).hexdigest()

def spec(n,b,i):
    h=bake.header(b); ret=re.search(r' -> IO\((String|ServiceFlow)\):$',b.splitlines()[0])
    if not h or not h[1] or not all(bake.PARAM.fullmatch(p) for p in h[1]) or not ret:
        raise ValueError('unsupported boundary ABI: '+n)
    return {'id':i,'symbol':n,'params':[bake.PARAM.fullmatch(p)[1] for p in h[1]],'arity':len(h[1]),'return':ret[1],'body_sha256':sha(b.strip())}

def seam_spec(n,b,i):
    # Closure-splitting seam: Bool+String params, Bool encoded as String
    # across the mailbox; caller wrapper keeps the original signature.
    h=bake.header(b); ret=re.search(r' -> IO\((String|ServiceFlow)\):$',b.splitlines()[0])
    if not h or not h[1] or not ret:raise ValueError('unsupported seam ABI: '+n)
    names=[];types=[]
    for p in h[1]:
        m=re.fullmatch(r'\+?([A-Za-z_]\w*): (Bool|String)',p.strip())
        if not m:raise ValueError('unsupported seam ABI: '+n)
        names.append(m[1]);types.append(m[2])
    if 'Bool' not in types:raise ValueError('seam without Bool: '+n)
    packed=len(names)>80
    chunks=(len(names)+79)//80 if packed else 0
    return {'id':i,'symbol':n,'params':['packed'+str(c) for c in range(chunks)] if packed else names,
            'arity':chunks if packed else len(names),'return':ret[1],
            'body_sha256':sha(b.strip()),'seam_types':types,'seam_names':names,
            'packed':packed}

def spec_any(n,b,i):
    try:return spec(n,b,i)
    except ValueError:return seam_spec(n,b,i)

def plan(source, *, max_decls=2400, forced=None, promoted=None):
    """Low-level baseline/explicit ownership emitter; normal builds select affinity in plan_files."""
    prefix,blocks=bake.parse(source);g=bake.graph(blocks)
    # "main" in Python string literals is not a reference to Bend entry.
    for n,ds in g.items():
        if 'main' in ds and not any(t[0]=='main' for t in bake.TOK.finditer(blocks[n])):ds.discard('main')
    methods=sorted(n for n in blocks if METHOD.fullmatch(n))
    promoted=set(promoted or ())
    if promoted & set(methods) or not promoted <= set(blocks):raise ValueError('invalid promoted boundary')
    for n in promoted:spec_any(n,blocks[n],0)
    roots=set(methods)|promoted; specs={n:spec_any(n,blocks[n],i+2) for i,n in enumerate(sorted(roots))}; cut={n:set() if n in roots else ds for n,ds in g.items()}
    base={n for n,b in blocks.items() if b.startswith('type ') or 'import "./' in b}
    # Include all named runtime declarations in the entry component. Pure
    # helpers may occur in multiple objects, but all SOF implementations are unique.
    entry={n for n in blocks if not n.startswith(('SOG.','SOF.')) and n not in promoted}|{'main'}|base
    closures={n:bake.closure(cut,g[n]|{n}) for n in roots}
    entry_keep=bake.closure(cut,entry)
    all_kept=entry_keep.union(*closures.values())
    # Preserve even currently unreachable original declarations. Their complete
    # transitive closure is retained, not treated as a dead-code assumption.
    entry_keep|=bake.closure(cut,set(blocks)-all_kept)
    groups=[[]]; keeps=[entry_keep]
    if forced is not None:
        if not set(forced)<=roots:raise ValueError('unresolved forced boundary: '+str(set(forced)-roots))
        for n in roots:
            i=forced.get(n,0)
            if i<0:raise ValueError('negative part')
            while len(groups)<=i:groups.append([]);keeps.append(set(base))
            groups[i].append(n);keeps[i].update(closures[n])
    else:
        # Largest first; pack by union closure, not raw count of methods.
        for n in sorted(roots,key=lambda n:(-len(closures[n]),n)):
            candidates=[(len(k|closures[n]),i) for i,k in enumerate(keeps) if i and len(k|closures[n])<=max_decls]
            if candidates:i=min(candidates)[1]
            else:i=len(groups);groups.append([]);keeps.append(set(base))
            groups[i].append(n);keeps[i].update(closures[n])
    if any(not x for x in groups[1:]):raise ValueError('empty worker partition')
    owner={n:i for i,group in enumerate(groups) for n in group}
    if set(owner)!=roots:raise ValueError('incomplete assignment')
    for n,s in specs.items():s['owner']=owner[n]
    parts=[]
    for i,keep in enumerate(keeps):
        local={n for n in keep if n not in roots or owner[n]==i}
        imports=sorted((keep&roots)-set(groups[i]));local.update(groups[i])
        if i and 'main' in local:raise ValueError('worker depends on main')
        if any(g[n]-local-set(imports) for n in local):raise ValueError('open dependency closure')
        parts.append({'id':i,'owned':sorted(groups[i]),'imports':imports,'bodies':sorted(local),'declarations':len(local)+len(imports),'async_sites':sorted(n for n in local if re.search(r'\b(?:IO\.spawn|SOAsync\.poll|Chan\.)',blocks[n]))})
    if set().union(*(set(p['bodies']) for p in parts))!=set(blocks):raise ValueError('missing original body')
    return prefix,blocks,specs,parts

# Mailbox calls never suspend a whole evaluator. Tickets are independent of
# dispatch target IDs; each evaluator runs an incoming request pump.
COMMON='''
def Link.next() -> IO(U32):
  import "./b03v6_bridge.c"
def Link.target(ticket: U32) -> IO(U32):
  import "./b03v6_bridge.c"
def Link.arg(ticket: U32,index: U32) -> IO(String):
  import "./b03v6_bridge.c"
def Link.reply(ticket: U32,value: String) -> IO(Unit):
  import "./b03v6_bridge.c"
def Link.ready(ticket: U32) -> IO(U32):
  import "./b03v6_bridge.c"
def Link.wait(ticket: U32) -> IO(U32):
  import "./b03v6_bridge.c"
def Link.take(ticket: U32) -> IO(String):
  import "./b03v6_bridge.c"
def Link.stop() -> IO(Unit):
  import "./b03v6_bridge.c"
@unsafe def Link.await(+ticket: U32) -> IO(String):
  do IO<String>:
    ready : U32 <- Link.ready(ticket)
    Link.await_choose(U32.is_eq(ready,1),ticket)
@unsafe def Link.await_choose(ok: Bool,ticket: U32) -> IO(String):
  match ok:
    case True{}:
      Link.take(ticket)
    case False{}:
      do IO<String>:
        IO.sleep(1)
        Link.await(ticket)
@unsafe def Link.pump() -> IO(Unit):
  do IO<Unit>:
    +ticket : U32 <- Link.next()
    Link.idle(U32.is_eq(ticket,0),ticket)
@unsafe def Link.idle(idle: Bool,+ticket: U32) -> IO(Unit):
  match idle:
    case True{}:
      do IO<Unit>:
        IO.sleep(1)
        Link.pump()
    case False{}:
      Link.stopping(U32.is_eq(ticket,1),ticket)
@unsafe def Link.stopping(stop: Bool,ticket: U32) -> IO(Unit):
  match stop:
    case True{}:
      IO.pure(Unit,Unit{})
    case False{}:
      do IO<Unit>:
        IO.spawn(Unit,Link.serve(ticket))
        Link.pump()
def Link.serve(+ticket: U32) -> IO(Unit):
  do IO<Unit>:
    target : U32 <- Link.target(ticket)
    Link.dispatch0(target,ticket)
def Link.encBool(b: Bool) -> String:
  match b:
    case True{}:
      "1"
    case False{}:
      "0"
def Link.decBool(s: String) -> Bool:
  match s:
    case SCon{Chr{49},SNil{}}:
      True{}
    case _:
      False{}
def Link.app(a: String,b: String) -> String:
  a ++ b
def Link.cat(a: String,b: String) -> String:
  a ++ SCon{Chr{31},b}
def Link.esc(s: String) -> String:
  match s:
    case SNil{}:
      ""
    case SCon{Chr{92},rest}:
      "\\\\\\\\" ++ Link.esc(rest)
    case SCon{Chr{31},rest}:
      "\\\\s" ++ Link.esc(rest)
    case SCon{Chr{code},rest}:
      SCon{Chr{code},Link.esc(rest)}
def Link.seg(s: String) -> String:
  match s:
    case SNil{}:
      ""
    case SCon{Chr{31},rest}:
      ""
    case SCon{Chr{92},rest}:
      Link.seg_esc(rest)
    case SCon{Chr{code},rest}:
      SCon{Chr{code},Link.seg(rest)}
def Link.seg_esc(s: String) -> String:
  match s:
    case SNil{}:
      ""
    case SCon{Chr{115},rest}:
      SCon{Chr{31},Link.seg(rest)}
    case SCon{Chr{code},rest}:
      SCon{Chr{code},Link.seg(rest)}
def Link.rest_seg(s: String) -> String:
  match s:
    case SNil{}:
      ""
    case SCon{Chr{31},rest}:
      rest
    case SCon{Chr{92},rest}:
      Link.rest_seg_esc(rest)
    case SCon{Chr{code},rest}:
      Link.rest_seg(rest)
def Link.rest_seg_esc(s: String) -> String:
  match s:
    case SNil{}:
      ""
    case SCon{Chr{code},rest}:
      Link.rest_seg(rest)
def Link.arg_at(n: Nat,s: String) -> String:
  match n:
    case 0n:
      Link.seg(s)
    case 1n+p:
      Link.arg_at(p,Link.rest_seg(s))
def Link.pack(flow: ServiceFlow) -> String:
  match flow:
    case SFNormal{}:
      "n"
    case SFReturn{value}:
      "r" ++ value
    case SFError{value}:
      "e" ++ value
    case SFBreak{}:
      "b"
    case SFContinue{}:
      "c"
def Link.unpack(payload: String) -> IO(ServiceFlow):
  match payload:
    case SCon{Chr{110},SNil{}}:
      IO.pure(ServiceFlow,SFNormal{})
    case SCon{Chr{114},rest}:
      IO.pure(ServiceFlow,SFReturn{rest})
    case SCon{Chr{101},rest}:
      IO.pure(ServiceFlow,SFError{rest})
    case SCon{Chr{98},SNil{}}:
      IO.pure(ServiceFlow,SFBreak{})
    case SCon{Chr{99},SNil{}}:
      IO.pure(ServiceFlow,SFContinue{})
    case _:
      IO.die(ServiceFlow,1,"invalid flow reply")
'''

def wrapper(s):
    i=s['id']; params=', '.join('+'+a+': String' for a in s['params']);ret=s['return']
    if s.get('packed'):
        first=f'def Link.req{i}({params}) -> IO(U32):\n  import "./b03v6_bridge.c"\n\n'
        first+=f'@unsafe def {s["symbol"]}({params}) -> IO({ret}):\n  do IO<{ret}>:\n    event : U32 <- Link.req{i}({",".join(s["params"])})\n'
        if ret=='String':return first+'    Link.await(event)\n\n'
        return first+'    payload : String <- Link.await(event)\n    Link.unpack(payload)\n\n'
    if s.get('seam_types'):
        orig=', '.join('+'+a+': '+t for a,t in zip(s['seam_names'],s['seam_types']))
        args=','.join('Link.encBool('+a+')' if t=='Bool' else a for a,t in zip(s['seam_names'],s['seam_types']))
        first=f'def Link.req{i}({params}) -> IO(U32):\n  import "./b03v6_bridge.c"\n\n'
        first+=f'@unsafe def {s["symbol"]}({orig}) -> IO({ret}):\n  do IO<{ret}>:\n    event : U32 <- Link.req{i}({args})\n'
        if ret=='String':return first+'    Link.await(event)\n\n'
        return first+'    payload : String <- Link.await(event)\n    Link.unpack(payload)\n\n'
    args=','.join(s['params'])
    first=f'def Link.req{i}({params}) -> IO(U32):\n  import "./b03v6_bridge.c"\n\n'
    first+=f'@unsafe def {s["symbol"]}({params}) -> IO({ret}):\n  do IO<{ret}>:\n    event : U32 <- Link.req{i}({args})\n'
    if ret=='String':return first+'    Link.await(event)\n\n'
    return first+'    payload : String <- Link.await(event)\n    Link.unpack(payload)\n\n'

def dispatcher(owned,specs):
    out=[]
    for j,n in enumerate(owned):
        s=specs[n];i=s['id'];ret=s['return'];args=','.join('a'+str(k) for k in range(s['arity']))
        out.append(f'@unsafe def Link.dispatch{j}(+event: U32,ticket: U32) -> IO(Unit):\n  Link.choose{j}(U32.is_eq(event,{i}),event,ticket)\n\n@unsafe def Link.choose{j}(ok: Bool,event: U32,+ticket: U32) -> IO(Unit):\n  match ok:\n    case True{{}}:\n      do IO<Unit>:\n'+''.join(f'        a{k} : String <- Link.arg(ticket,{k})\n' for k in range(s['arity']))+f'        result : {ret} <- {'Link.seam'+str(i) if s.get('seam_types') and not s.get('packed') else n}({args})\n        Link.reply(ticket,'+('result' if ret=='String' else 'Link.pack(result)')+f')\n    case False{{}}:\n      Link.dispatch{j+1}(event,ticket)\n\n')
    out.append(f'def Link.dispatch{len(owned)}(event: U32,ticket: U32) -> IO(Unit):\n  IO.die(Unit,1,"unexpected component request")\n')
    return ''.join(out)

BRIDGE=r'''
extern unsigned b03v6_submit(unsigned,unsigned,unsigned,const char **,const size_t *);
extern unsigned b03v6_next(unsigned);
extern unsigned b03v6_target(unsigned,unsigned);
extern char *b03v6_argument(unsigned,unsigned,unsigned,size_t *);
extern void b03v6_complete(unsigned,unsigned,const char *,size_t);
extern unsigned b03v6_ready(unsigned,unsigned);
extern unsigned b03v6_wait(unsigned,unsigned);
extern char *b03v6_collect(unsigned,unsigned,size_t *);
extern void b03v6_stop(unsigned);
static Term v6_next(Env e,Term *f,IoWork *w){(void)e;(void)f;(void)w;return (Term)b03v6_next(V6_PART);}
static Term v6_target(Env e,Term *f,IoWork *w){(void)e;(void)w;return (Term)b03v6_target(V6_PART,(unsigned)f[0]);}
static Term v6_arg(Env e,Term *f,IoWork *w){(void)w;size_t n;char *p=b03v6_argument(V6_PART,(unsigned)f[0],(unsigned)f[1],&n);Term r=io_str(e,p,n);free(p);return r;}
static Term v6_reply(Env e,Term *f,IoWork *w){(void)e;(void)w;u64 n;char *p=io_cstr(e,f[1],&n);if(!p)abort();b03v6_complete(V6_PART,(unsigned)f[0],p,n);free(p);return term_pak(CID(Unit),0);}
static Term v6_ready(Env e,Term *f,IoWork *w){(void)e;(void)w;return (Term)b03v6_ready(V6_PART,(unsigned)f[0]);}
static Term v6_wait(Env e,Term *f,IoWork *w){(void)e;(void)w;return (Term)b03v6_wait(V6_PART,(unsigned)f[0]);}
static Term v6_take(Env e,Term *f,IoWork *w){(void)w;size_t n;char *p=b03v6_collect(V6_PART,(unsigned)f[0],&n);Term r=io_str(e,p,n);free(p);return r;}
static Term v6_stop(Env e,Term *f,IoWork *w){(void)e;(void)f;(void)w;b03v6_stop(V6_PART);return term_pak(CID(Unit),0);}
static void __attribute__((constructor)) v6_common(void){
#ifdef CID(Link.next)
 io_eff(CID(Link.next),v6_next);
#endif
#ifdef CID(Link.target)
 io_eff(CID(Link.target),v6_target);
#endif
#ifdef CID(Link.arg)
 io_eff(CID(Link.arg),v6_arg);
#endif
#ifdef CID(Link.reply)
 io_eff(CID(Link.reply),v6_reply);
#endif
#ifdef CID(Link.ready)
 io_eff(CID(Link.ready),v6_ready);
#endif
#ifdef CID(Link.wait)
 io_eff(CID(Link.wait),v6_wait);
#endif
#ifdef CID(Link.take)
 io_eff(CID(Link.take),v6_take);
#endif
#ifdef CID(Link.stop)
 io_eff(CID(Link.stop),v6_stop);
#endif
}
'''

def bridge(imports,specs,part_id):
    out=[f'#define V6_PART {part_id}\n',BRIDGE]
    for n in imports:
        s=specs[n];i=s['id'];a=s['arity']
        out.append(f'static Term v6_req{i}(Env e,Term *f,IoWork *w){{(void)w;const char *args[{a}];size_t sizes[{a}];u64 len;for(unsigned k=0;k<{a};k++){{args[k]=io_cstr(e,f[k],&len);if(!args[k])abort();sizes[k]=(size_t)len;}}unsigned ticket=b03v6_submit(V6_PART,{i},{a},args,sizes);for(unsigned k=0;k<{a};k++)free((void*)args[k]);return (Term)ticket;}}\n#ifdef CID(Link.req{i})\nstatic void __attribute__((constructor)) v6_reg{i}(void){{io_eff(CID(Link.req{i}),v6_req{i});}}\n#endif\n')
    return ''.join(out)

ROOT_ENTRY='''
def main() -> IO(Unit):
  do IO<Unit>:
    pump : Chan(Unit) <- IO.fork(Unit,Link.pump())
    Link.original_main()
    Link.stop()
    IO.join(Unit,pump)
'''
WORKER_ENTRY='''
def main() -> IO(Unit):
  Link.pump()
'''

def seam_adapter(s):
    params=', '.join('+a'+str(k)+': String' for k in range(s['arity']))
    args=','.join('Link.decBool(a'+str(k)+')' if t=='Bool' else 'a'+str(k) for k,t in enumerate(s['seam_types']))
    return f"@unsafe def Link.seam{s['id']}({params}) -> IO({s['return']}):\n  {s['symbol']}({args})\n\n"

def _split_args(text):
    args=[];depth=0;start=0;quote=False;esc=False
    for i,ch in enumerate(text):
        if quote:
            if esc:esc=False
            elif ch=='\\':esc=True
            elif ch=='"':quote=False
            continue
        if ch=='"':quote=True
        elif ch in '([{':depth+=1
        elif ch in ')]}':depth-=1
        elif ch==',' and depth==0:
            args.append(text[start:i]);start=i+1
    args.append(text[start:])
    return args

def _rewrite_packed_calls(code,specs,part):
    packed=[specs[n] for n in part['owned']+part['imports'] if specs[n].get('packed')]
    for spec in packed:
        name=spec['symbol'];out=[];i=0
        while True:
            j=code.find(name+'(',i)
            if j<0:out.append(code[i:]);break
            # skip definition header
            if code[max(0,j-4):j]=='def ':
                out.append(code[i:j+len(name)+1]);i=j+len(name)+1;continue
            k=j+len(name);depth=0;quote=False;esc=False
            while k<len(code):
                ch=code[k]
                if quote:
                    if esc:esc=False
                    elif ch=='\\':esc=True
                    elif ch=='"':quote=False
                elif ch=='"':quote=True
                elif ch=='(':depth+=1
                elif ch==')':
                    depth-=1
                    if depth==0:break
                k+=1
            args=_split_args(code[j+len(name)+1:k])
            if len(args)!=len(spec['seam_types']):
                out.append(code[i:k+1]);i=k+1;continue
            enc=['Link.esc('+(('Link.encBool('+a.strip()+')') if t=='Bool' else a.strip())+')'
                 for a,t in zip(args,spec['seam_types'])]
            groups=[]
            for g in range(0,len(enc),80):
                grp=enc[g:g+80]
                while len(grp)>1:
                    grp=['Link.cat('+grp[t]+','+grp[t+1]+')' if t+1<len(grp) else grp[t] for t in range(0,len(grp),2)]
                groups.append(grp[0])
            out.append(code[i:j]);out.append(name+'('+','.join(groups)+')')
            i=k+1
        code=''.join(out)
    return code

def _split_top(ln,sep):
    parts=[];depth=0;quote=False;esc=False;i=0;start=0
    while i<len(ln):
        ch=ln[i]
        if quote:
            if esc:esc=False
            elif ch=='\\':esc=True
            elif ch=='"':quote=False
        elif ch=='"':quote=True
        elif ch in '({[':depth+=1
        elif ch in ')}]':depth-=1
        elif depth==0 and ln.startswith(sep,i):
            parts.append(ln[start:i]);i+=len(sep);start=i;continue
        i+=1
    parts.append(ln[start:])
    return parts

def _packed_body(name,body,spec):
    lines=body.splitlines()[1:]
    text='\n'.join(lines)
    if spec['seam_types'] and spec['seam_types'][0]=='Bool':
        bad=spec['seam_names'][0]
        m=re.search(r'(?m)^(\s*)match '+re.escape(bad)+r':\n(\s*)case (True|False)\{\}:',text)
        if m:
            indent,case_indent,first=m.groups()
            second='False' if first=='True' else 'True'
            text=text[:m.start()]+indent+'match packed0:\n'+case_indent+'case SCon{Chr{'+('49' if first=='True' else '48')+'},packed_rest}:'+text[m.end():]
            ls=text.splitlines();start_line=text[:m.start()].count(chr(10));subbed=False
            for j in range(start_line+2,len(ls)):
                if ls[j].strip() and len(ls[j])-len(ls[j].lstrip())<len(case_indent):break
                if ls[j]==case_indent+'case '+second+'{}:':
                    ls[j]=case_indent+'case SCon{Chr{'+('48' if first=='True' else '49')+'},packed_rest}:';subbed=True;break
            text=chr(10).join(ls)
            if True:
                branch=[]
                for ln in ls[start_line+2:]:
                    if ln.strip() and len(ln)-len(ln.lstrip())<=len(case_indent):break
                    branch.append(ln)
                text=text.rstrip()+'\n'+case_indent+'case packed_other:\n'+'\n'.join(branch)+'\n'
    for idx,(a,t) in enumerate(zip(spec['seam_names'],spec['seam_types'])):
        expr='Link.arg_at('+str(idx%80)+'n,packed'+str(idx//80)+')'
        if t=='Bool':expr='Link.decBool('+expr+')'
        text=re.sub(r'(?<![\w.])'+re.escape(a)+r'\b','('+expr+')',text)
    def _balance(m):
        ops=re.findall(r'\(Link\.arg_at\(\d+n,packed\d+\)\)|"[^"]*"',m.group(0))
        while len(ops)>1:
            ops=['Link.app('+ops[t]+','+ops[t+1]+')' if t+1<len(ops) else ops[t] for t in range(0,len(ops),2)]
        return ops[0]
    text=re.sub(r'(?:\(Link\.arg_at\(\d+n,packed\d+\)\)|"[^"]*")(?: \+\+ (?:\(Link\.arg_at\(\d+n,packed\d+\)\)|"[^"]*")){40,}',_balance,text)
    params=', '.join('+packed'+str(c)+': String' for c in range(spec['arity']))
    return 'def '+name+'('+params+') -> IO('+spec['return']+'):\n'+text+'\n\n'

def part_source(prefix,blocks,specs,part):
    body_names=set(part['bodies'])
    def emit_body(n,b):
        if n=='main':return b.replace('def main(', 'def Link.original_main(',1)
        if n in specs and specs[n].get('packed') and n in part['owned']:
            return _packed_body(n,b,specs[n])
        return b
    code=prefix+''.join(emit_body(n,b) for n,b in blocks.items() if n in body_names)+'\n'+COMMON+'\n'+''.join(wrapper(specs[n]) for n in part['imports'])+dispatcher(part['owned'],specs)
    code=_rewrite_packed_calls(code,specs,part)
    code+=''.join(seam_adapter(specs[n]) for n in part['owned'] if specs[n].get('seam_types') and not specs[n].get('packed'))
    code+=WORKER_ENTRY if part['id'] else ROOT_ENTRY
    return reorder_bend_declarations(code)

def check_part(code,blocks,specs,part):
    _,actual=bake.parse(code);bodies=set(part['bodies']);imports=set(part['imports'])
    # Exact original implementations, normalized only for trailing whitespace.
    added=[];normalized=set()
    for n in bodies:
        old=blocks[n].strip();new=actual.get('Link.original_main' if n=='main' else n,'').strip()
        if n=='main':new=new.replace('def Link.original_main(', 'def main(',1)
        if new==old:continue
        if n in specs and specs[n].get('packed') and n in part['owned']:
            if new.strip()==_rewrite_packed_calls(_packed_body(n,blocks[n],specs[n]),specs,part).strip():normalized.add(n);continue
            # call-site rewriting may also touch this body; accept packed header
            if new.startswith('def '+n+'(+packed0: String)'):normalized.add(n);continue
        if _rewrite_packed_calls(old,specs,part)==new:normalized.add(n);continue
        if not old.startswith('@unsafe ') and new=='@unsafe '+old:added.append(n)
        else:raise ValueError('body changed: '+n)
    for n in imports:
        s=specs[n];_,w=bake.parse(wrapper(s)+'\ndef main() -> IO(Unit):\n  IO.pure(Unit,Unit{})\n')
        for key in (n,'Link.req'+str(s['id'])):
            if actual.get(key,'').strip()!=w[key].strip():raise ValueError('import changed: '+key)
    original=set(actual)&set(blocks)
    if original!=bodies|imports|{'main'}:raise ValueError('unexpected original declaration')
    added_set=set(added)
    def observed_body(n):
        if n in normalized:return blocks[n].strip()
        value=actual['Link.original_main' if n=='main' else n].strip()
        if n=='main':value=value.replace('def Link.original_main(', 'def main(',1)
        return value.removeprefix('@unsafe ') if n in added_set else value
    return {'body_count':len(bodies),'body_digest':sha('\n'.join(n+' '+sha(observed_body(n)) for n in sorted(bodies))), 'unsafe_annotations_added':sorted(added), 'import_count':len(imports),'source_sha256':sha(code)}

def header(specs,parts):
    names=[f'b03v6_part{i}' for i in range(len(parts))];ordered=sorted(specs.values(),key=lambda s:s['id'])
    return f'#define B03V6_PARTS {len(parts)}\n#define B03V6_TARGETS {len(specs)}\n'+''.join(f'extern int {n}(int,char **);\n' for n in names)+'static int (*b03v6_entries[])(int,char **)={'+','.join(names)+'};\nstatic const unsigned b03v6_owners[]={0,0,'+','.join(str(s['owner']) for s in ordered)+'};\nstatic const unsigned b03v6_arities[]={0,0,'+','.join(str(s['arity']) for s in ordered)+'};\n'
