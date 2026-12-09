"""Non-deployable diagnostic census of actual Stable Hub linker and lowering.
No Python application execution, no placeholder lowerings, no output executable.
"""
from __future__ import annotations
import argparse
import ast
from collections import Counter, defaultdict
import copy
import hashlib
import json
from pathlib import Path
import time
import uuid
from .coolify import discover, module_index, imports, read_python, HUB_CONTRACT
from .stable_hub_compile import ENTRY
from .service_objects import Compiler, Scope
from .syntax import TranslationError
from .service_dynamic_imports import prelink
from .service_generators import enabled

ROOT=Path(__file__).resolve().parents[2]

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None

def loc(path,n):return (path,getattr(n,'lineno',0),getattr(n,'col_offset',-1)+1)

def position(k):return dict(zip(('path','line','column'),k))

def category(msg):
    s=msg.lower()
    if 'native compiler exit' in s:return 'GENERATED_BEND_OR_NATIVE_LINK'
    if any(x in s for x in ('dispatch','descriptor','method resolution','method not','class identity')):return 'OBJECT_DISPATCH'
    if any(x in s for x in ('foreign','stdlib','library','external','sdk','import','namespace','module identity')):return 'LIBRARY_OR_LINKAGE'
    if any(x in s for x in ('primitive','builtin call','native adapter','abi')):return 'NATIVE_PRIMITIVE_OR_BUILTIN'
    return 'PYTHON_SEMANTICS_OR_LOWERING'

class Census(ast.NodeVisitor):
    def __init__(self,path,module,index):
        self.path,self.module,self.index=path,module,index
        self.owner=[];self.context=[];self.calls=[];self.imports=[];self.definitions=[]
    @property
    def qualname(self):return self.module+':'+('.'.join(self.owner) or '@module')
    def scoped(self,n,name,body):
        for d in getattr(n,'decorator_list',[]):self.visit(d)
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.Lambda)):
            self.visit(n.args)
            if getattr(n,'returns',None):self.visit(n.returns)
        if isinstance(n,ast.ClassDef):
            for x in [*n.bases,*n.keywords]:self.visit(x)
        self.owner.append(name)
        self.definitions.append({**position(loc(self.path,n)),'owner':self.qualname,'kind':type(n).__name__,'end_line':getattr(n,'end_lineno',0)})
        for x in body:self.visit(x)
        self.owner.pop()
    def visit_FunctionDef(self,n):self.scoped(n,n.name,n.body)
    visit_AsyncFunctionDef=visit_FunctionDef
    def visit_ClassDef(self,n):self.scoped(n,n.name,n.body)
    def visit_Lambda(self,n):self.scoped(n,f'<lambda@{n.lineno}:{n.col_offset+1}>',[n.body])
    def visit_Call(self,n):
        self.calls.append({**position(loc(self.path,n)),'owner':self.qualname,'callee':ast.unparse(n.func),'context':list(self.context)})
        self.generic_visit(n)
    def visit_Import(self,n):
        package=self.module if self.path.endswith('/__init__.py') else self.module.rpartition('.')[0]
        for target in imports(n,package,self.index):
            self.imports.append({**position(loc(self.path,n)),'owner':self.qualname,'target':target,'repo_path':self.index.get(target),'context':list(self.context)})
    visit_ImportFrom=visit_Import
    def conditional(self,n):
        self.context.append(f'{type(n).__name__}@{n.lineno}');self.generic_visit(n);self.context.pop()
    visit_If=visit_For=visit_AsyncFor=visit_While=visit_Try=visit_TryStar=visit_Match=visit_IfExp=visit_BoolOp=conditional

def census(root,paths):
    index=module_index(root);inverse={v:k for k,v in index.items()}
    out={k:[] for k in ('calls','imports','definitions','errors')}
    for path in sorted(paths):
        try:
            module=inverse.get(path,path.removesuffix('.py').replace('/','.').removesuffix('.__init__'))
            v=Census(path,module,index);v.visit(ast.parse(read_python(root/path),filename=path))
            for k in ('calls','imports','definitions'):out[k].extend(getattr(v,k))
        except (OSError,SyntaxError,UnicodeError) as e:out['errors'].append({'path':path,'error':str(e)})
    return out

class DiagnosticCompiler(Compiler):
    def __init__(self,*a,**kw):
        self.observed={};self.diagnostics=[];self.units=[];self._site=[];self._unit='@link';self._labels={};self._edges=set();self._seen=set()
        super().__init__(*a,**kw)
    def compile(self,**kwargs):
        raise RuntimeError("diagnostic compiler does not emit a whole executable")
    def record(self,e,phase,site=('',0,0)):
        if isinstance(e,TranslationError):
            row={**position((e.source,e.line,e.column)),'message':e.message,'category':category(e.message)}
        else:row={**position(site),'message':f'{type(e).__name__}: {e}','category':'COMPILER_OR_AUDIT_INTERNAL_ERROR'}
        row.update(phase=phase,unit=self._unit)
        key=tuple(row[k] for k in ('path','line','column','message','unit'))
        if key not in self._seen:self._seen.add(key);self.diagnostics.append(row)
        return row
    def call_expr(self,n,sc):
        key=(*loc(sc.module.path,n),ast.unparse(n.func))
        row=self.observed.setdefault(key,{**position(key[:3]),'callee':key[3],**{k:set() for k in ('units','bindings','native_commands','generated_references','dispatch_candidates','outcomes')}})
        row['units'].add(self._unit);self._site.append(row)
        try:
            try:ref=self.lookup_binding(n.func,sc)
            except TranslationError:ref=None
            if ref:row['bindings'].add('.'.join(str(x) for x in ref if x is not None))
            result=super().call_expr(n,sc);row['outcomes'].add('LOWERED_FRAGMENT');return result
        except Exception:row['outcomes'].add('REJECTED_OR_DEPENDENT_REJECTION');raise
        finally:self._site.pop()
    def label(self,mod,name):
        label=super().label(mod,name);self._labels[label]=mod.name+':'+name;return label
    def call(self,name,*args):
        if name in self._labels:
            target=self._labels[name];self._edges.add((self._unit,target,'GENERATED_REFERENCE'))
            if self._site:self._site[-1]['generated_references'].add(target)
        return super().call(name,*args)
    def value_call(self,n,sc,mod,name):
        target=mod.name+':'+name
        self._edges.add((self._unit,target,'VALUE_LIBRARY_REFERENCE'))
        if self._site:self._site[-1]['generated_references'].add(target)
        return super().value_call(n,sc,mod,name)
    def command(self,cmd):
        prefix,_,label=cmd.partition(':')
        if prefix in ('callback','thread') and label in self._labels:
            self._edges.add((self._unit,self._labels[label],'DEFERRED_TARGET_REFERENCE'))
        if self._site:self._site[-1]['native_commands'].add(cmd)
        self._edges.add((self._unit,cmd,'NATIVE_COMMAND'))
    def raw(self,command,args=()):self.command(command);return super().raw(command,args)
    def rawtext(self,command,value):self.command(command);return super().rawtext(command,value)
    def linked_method_call(self,n,sc,name,rows):
        if self._site:self._site[-1]['dispatch_candidates'].update(owner.name+':'+oc+'.'+name for _,_,owner,oc,_ in rows)
        return super().linked_method_call(n,sc,name,rows)
    def compile_function(self,mod,name,fn,cls=None,*,outer=None,label=None):
        old=self._unit;self._unit=mod.name+':'+name
        try:return super().compile_function(mod,name,fn,cls,outer=outer,label=label)
        finally:self._unit=old
    def stmt(self,n,sc):
        try:return super().stmt(n,sc)
        except TranslationError as e:self.record(e,'statement_lowering',loc(sc.module.path,n));raise
    def block(self,body,sc):
        # Continue across siblings, never return a placeholder for a failed block.
        parts=[];errors=[]
        for n in body:
            state={k:copy.copy(v) if isinstance(v,(dict,list,set)) else v for k,v in vars(sc).items()}
            try:parts.append(self.stmt(n,sc))
            except TranslationError as e:errors.append(e);vars(sc).clear();vars(sc).update(state)
        if errors:raise errors[0]
        if not parts:return self.fn('ServiceFlow',['frame'],[self.pure('ServiceFlow','SFNormal{}')])
        rest=parts[-1]
        for first in reversed(parts[:-1]):rest=self.fn('ServiceFlow',['frame'],self.flow_then(self.call(first,'frame'),['frame'],[self.call(rest,'frame')]))
        return rest
    def isolate(self):
        p=copy.copy(self)
        shared={'observed','diagnostics','units','_edges','_seen','_labels','modules','module'}
        for k,v in vars(self).items():
            if k not in shared and isinstance(v,(list,set,dict)):setattr(p,k,copy.copy(v))
        p.defs=[];p._site=[]
        return p
    def attempt(self,mod,name,node,operation):
        p=self.isolate();p._unit=mod.name+':'+name
        row={**position(loc(mod.path,node)),'unit':p._unit,'status':'FRAGMENT_LOWERED_NOT_VERIFIED'}
        try:operation(p)
        except Exception as e:row.update(status='REJECTED' if isinstance(e,TranslationError) else 'INTERNAL_ERROR',diagnostic=p.record(e,'unit_lowering',loc(mod.path,node)))
        self.serial=max(self.serial,p.serial)
        self.units.append(row)
    def probe_units(self):
        for mod in list(self.modules.values()):
            print('B03_CLOSURE MODULE',mod.name,flush=True)
            if mod.value_library:
                self.units.append({'path':mod.path,'unit':mod.name,'status':'VALUE_LIBRARY_LINKED_SEPARATE_BACKEND'});continue
            for name,fn in mod.functions.items():
                if name=='__getattr__' and mod.deferred_module_hook:
                    self.units.append({'path':mod.path,'unit':mod.name+':'+name,'status':'DEFERRED_HOOK_EXCLUDED'});continue
                self.attempt(mod,name,fn,lambda p:p.compile_function(mod,name,fn))
            for table,marker,owner in [(mod.classes,'',True),(mod.classmethods,'@classmethod:',False),(mod.properties,'@property:',True)]:
                for cls,methods in table.items():
                    for name,fn in methods.items():
                        qualified=cls+'.'+marker+name
                        self.attempt(mod,qualified,fn,lambda p:p.compile_function(mod,qualified,fn,cls if owner else None))
            for kind,node,_ in mod.initializers:
                if kind in ('import','snapshot'):
                    self._edges.add((mod.name+':@module',(node if kind=='import' else node[0])+':@module','LINKER_INITIALIZER_OR_SNAPSHOT'));continue
                if kind=='record_default':
                    _,node=node;action=lambda p:p.expr(node,Scope(mod,top=True,init=True))
                else:action=lambda p:p.stmt(node,Scope(mod,top=True,init=True))
                self.attempt(mod,'@module',node,action)
            for parent in mod.parents:self._edges.add((mod.name+':@module',parent+':@module','LINKER_PARENT_INITIALIZER'))

def strict(root,without_temporal,*,native=False,bend='bend',wsl=False,timeout=600):
    row={'status':'REJECTED','native_status':'BLOCKED_BY_SOURCE_TRANSLATION' if native else 'NOT_REQUESTED'}
    try:
        c=Compiler(read_python(root/ENTRY),ENTRY,project_root=root,without_temporal=without_temporal)
        code=c.compile(service_entry=True)
        row.update(status='STRICT_SOURCE_EMITTED_NOT_CERTIFIED',bend_sha256=hashlib.sha256(code.encode()).hexdigest())
    except Exception as e:
        row.update(diagnostic=str(e),category=category(str(e)) if isinstance(e,TranslationError) else 'COMPILER_OR_AUDIT_INTERNAL_ERROR')
        if isinstance(e,TranslationError):row.update(path=e.source,line=e.line,column=e.column)
        return row
    if native:
        from .build import compile_native,unpack_native
        from .native_execution import preflight
        from .proof_gate import version_ready
        try:
            pre=preflight(bend,wsl=wsl)
            if not version_ready(pre,wsl=wsl):row.update(native_status='TOOLCHAIN_UNAVAILABLE',toolchain=str(pre.detail))
            else:
                _,ch,bh=unpack_native(compile_native(code,bend,wsl,timeout));row.update(native_status='STRICT_NATIVE_BUILT_DISCARDED_NOT_CERTIFIED',compiler_sha256=ch,binary_sha256=bh)
        except Exception as e:row.update(native_status='NATIVE_BUILD_FAILED',native_diagnostic=str(e),native_category=category(str(e)))
    return row

def save(path,data):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(data,indent=2,sort_keys=True)+'\n',encoding='utf8');tmp.replace(path)

def run(root,folder,*,without_temporal=False,native=False,bend='bend',wsl=False,timeout=600):
    root=Path(root).resolve();folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    svc=next(x for x in discover(root) if x.name=='stable_hub')
    paths=set(svc.modules)|set(svc.required)|{HUB_CONTRACT,ENTRY}
    compiler_paths={p.relative_to(root).as_posix() for p in (root/'tools/python3_to_bend2').iterdir() if p.is_file() and p.suffix in ('.py','.h','.c','.bend','.js')}
    before={p:sha(root/p) for p in sorted(paths|compiler_paths)}
    source=census(root,{p for p in paths if p.endswith('.py') and (root/p).is_file()});save(folder/'source-census.json',source)
    report={'schema':'py3-bend2.production-closure-audit.v1','status':'RUNNING','production_promotion':False,'entry':ENTRY,'without_temporal':without_temporal,'input_sha256':before,'declared_modules':list(svc.modules),'declared_external_packages':list(svc.external),'missing_inputs':list(svc.missing),'dynamic_import_sites':list(svc.dynamic_import_sites),'runtime_differential':{'status':'NOT_RUN','reason':'Audit never executes an application or test binary.'},'limitations':['Static source membership is not runtime reachability.','Generated references may be conditional or deferred; dispatch candidates are not selected runtime receivers.','Sibling recovery stops at rejected compound constructs; unobserved calls remain explicit.','Independent probes do not verify combined Bend output or native ABI behavior.','Original source census includes excluded and transformed code; linker enrollment is separate.']}
    save(folder/'report.json',report);print('B03_CLOSURE STRICT_ENTRY BEGIN',flush=True)
    report['strict']=strict(root,without_temporal,native=native,bend=bend,wsl=wsl,timeout=timeout)
    print('B03_CLOSURE STRICT_ENTRY',report['strict']['status'],report['strict'].get('diagnostic',''),flush=True);save(folder/'report.json',report)
    c=DiagnosticCompiler.__new__(DiagnosticCompiler)
    try:
        c.__init__(read_python(root/ENTRY),ENTRY,project_root=root,without_temporal=without_temporal)
        c.service_entry=True;prelink(c);c.generator_runtime=enabled(c);report['link_status']='PRELINK_COMPLETE';c.probe_units()
    except Exception as e:report['link_status']='PRELINK_OR_AUDIT_FAILED';c.record(e,'prelink_or_audit')
    report['linked_modules']=[{'name':m.name,'path':m.path,'source_text_sha256':m.source_text_sha256,'backend':'value' if m.value_library else 'service_objects'} for m in getattr(c,'modules',{}).values()]
    observed=[{k:sorted(v) if isinstance(v,set) else v for k,v in row.items()} for row in c.observed.values()]
    bysite={(r['path'],r['line'],r['column'],r['callee']) for r in observed};linked={m['path'] for m in report['linked_modules']}
    for r in source['calls']:
        r['compiler_observation']='OBSERVED_AT_SAME_SOURCE_SITE' if (r['path'],r['line'],r['column'],r['callee']) in bysite else ('LINKED_MODULE_SITE_NOT_OBSERVED' if r['path'] in linked else 'NOT_IN_COMPILER_ENROLLMENT')
    save(folder/'source-census.json',source)
    edges=[{'caller':a,'target':b,'kind':k} for a,b,k in sorted(c._edges)]
    save(folder/'compiler-observations.json',{'calls':observed,'edges':edges,'units':c.units})
    groups=defaultdict(list)
    for d in c.diagnostics:groups[(d['category'],d['message'])].append(d)
    report['blocker_groups']=[{'category':k[0],'message':k[1],'sites':v,'count':len(v)} for k,v in sorted(groups.items())]
    report['summary']={'source_calls':len(source['calls']),'source_imports':len(source['imports']),'source_definitions':len(source['definitions']),'source_observations':dict(Counter(r['compiler_observation'] for r in source['calls'])),'compiler_observed_calls':len(observed),'edges_by_kind':dict(Counter(r['kind'] for r in edges)),'units_by_status':dict(Counter(r['status'] for r in c.units)),'diagnostic_groups':len(groups),'diagnostic_sites':len(c.diagnostics),'linked_modules':len(linked),'source_parse_errors':source['errors']}
    report['source_integrity']='PASS' if all(sha(root/p)==v for p,v in before.items()) else 'FAIL'
    report['status']='AUDIT_INCOMPLETE' if report['link_status']!='PRELINK_COMPLETE' or source['errors'] or svc.missing or report['source_integrity']!='PASS' or any(r['status']=='INTERNAL_ERROR' for r in c.units) else 'DIAGNOSTIC_INVENTORY_COMPLETE_NOT_CLOSURE_CERTIFIED'
    save(folder/'report.json',report)
    from .b03_closure_map import write_map
    write_map(folder)
    print('B03_CLOSURE',report['status'],json.dumps(report['summary'],sort_keys=True),flush=True);return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--project-root',type=Path,default=ROOT);p.add_argument('--without-temporal',action='store_true');p.add_argument('--native',action='store_true',help='Strict full-source build only; discard ELF, never execute');p.add_argument('--wsl',action='store_true');p.add_argument('--bend',default='bend');p.add_argument('--timeout',type=int,default=600)
    a=p.parse_args(argv);folder=a.project_root/'runtime/reports/python3_to_bend2_b03_closure'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    r=run(a.project_root,folder,without_temporal=a.without_temporal,native=a.native,bend=a.bend,wsl=a.wsl,timeout=a.timeout);print('REPORT',folder/'report.json',flush=True);return 0 if r['status']=='DIAGNOSTIC_INVENTORY_COMPLETE_NOT_CLOSURE_CERTIFIED' else 2

if __name__=='__main__':raise SystemExit(main())
