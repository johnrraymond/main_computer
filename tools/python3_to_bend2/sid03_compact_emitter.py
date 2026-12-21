"""Fresh scoped controls for the existing B03V9B compact native emitter.

No old SLH certificate is inferred, no checker/ownership bypass, no stock
fallback for a failing large component. All comparisons use the same bounded
cgroup runner as the partition build and exact stock input recipes.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile

from . import b03v7_bend_perf_smoke as v7
from . import b03v8_selective_emission as v8
from . import b03v9b_compact_dependencies as compact
from . import b03v9_certify_and_build as v9
from . import sid03_term_memory as term_memory
from . import b03v_native_bakeoff as bake
from .docker_guest import atomic_json


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def inventory(root):
    return {p.relative_to(root).as_posix(): v7.digest(p)
            for p in root.rglob('*') if p.is_file()}


def fixed_point(log):
    rows = v7.stages(log.read_text(encoding='utf8', errors='replace'))
    last = next((x for x in reversed(rows) if x['event'] == 'PASS_END'), {})
    require(last.get('facts_before') is not None and last['facts_before'] == last.get('facts_after'),
            'compact ownership fixed point not observed')
    require(any(x['event'] == 'COMPACT_DEPENDENCIES' for x in rows) and
            any(x['event'] == 'C_WRITTEN' for x in rows), 'compact emitter profile incomplete')
    return {'facts_final': last['facts_after'], 'units_emitted': last['units_emitted'],
            'passes': last['pass'], 'profile': rows}


class Scope:
    def __init__(self, scratch, folder, env, budget, *, cache=None, weak_values=False):
        self.weak_values = weak_values
        self.scratch, self.folder = Path(scratch), Path(folder)
        self.env, self.budget = dict(env), budget
        self.env.pop('B03V8_TRACE_PATH', None)
        self.cache = Path(cache) if cache is not None else v7.CACHE
        self.folder.mkdir(parents=True, exist_ok=False)
        self.certificate = self.folder/'certification.json'
        self.report = {'status': 'INCOMPLETE', 'production_promotion': False, 'comparisons': [],
                       'scope': 'FRESH_SCOPED_C_EQUALITY_AND_OWNERSHIP_REJECTION_NOT_SERVICE_CERTIFICATION'}

    def prepare(self):
        require((self.cache/'receipt.json').is_file(),
                'B03V7 source cache unavailable; run b03v7_bend_perf_smoke --prepare-only on host')
        receipt = v7.verify_effects(self.cache, v7.enrolled(self.cache))
        require(receipt['commit'] == v8.COMMIT, 'pinned Bend source commit mismatch')
        require(v7.digest(self.cache/'bend2/comp.ts') == v8.COMP_SHA and
                v7.digest(self.cache/'bend2/main.ts') == v8.MAIN_SHA, 'pinned emitter source mismatch')
        expected = {k: h for k, h in receipt['files'].items() if k.startswith('bend2/')}
        require({'bend2/'+k: h for k,h in inventory(self.cache/'bend2').items()} == expected,
                'unexpected source cache inventory')
        bun = self.scratch/'bun'
        shutil.copyfile(self.cache/'bun', bun); bun.chmod(0o700)
        require(v7.digest(bun) == receipt['files']['bun'], 'Bun copy drift')
        require(subprocess.check_output([str(bun), '--version'], text=True).strip() == '1.3.14', 'Bun version mismatch')
        dest = self.scratch/'selective'; shutil.copytree(self.cache/'bend2', dest)
        require({'bend2/'+k: h for k,h in inventory(dest).items()} == expected, 'source copy drift')
        comp, main = v7.instrument((dest/'comp.ts').read_text(encoding='utf8'),
                                   (dest/'main.ts').read_text(encoding='utf8'), 8192)
        (dest/'comp.ts').write_text(term_memory.transform(compact.compact(comp, 1), weak_values=self.weak_values), encoding='utf8')
        (dest/'main.ts').write_text(main, encoding='utf8')
        self.files = {'bun': v7.digest(bun), **{'selective/'+k: h for k,h in inventory(dest).items()}}
        for k,h in expected.items():
            if k not in ('bend2/comp.ts','bend2/main.ts'):
                require(self.files['selective/'+k.removeprefix('bend2/')] == h, 'checker/Base/Lean/asset drift: '+k)
        self.command = (str(bun), str(dest/'main.ts'))
        self.identity = {'schema':'py2bend.sid03-compact-emitter.v1','commit':receipt['commit'],
                         'tool_inventory_sha256':v9.receipt_hash(self.files),
                         'comp_sha256':self.files['selective/comp.ts'], 'main_sha256':self.files['selective/main.ts'],
                         'bun_sha256':self.files['bun'], 'warmup_passes':1,'fold_fuel':8192,
                         'dependency_storage':'interned-negative-u32-v1',
                         'term_cache_policy':term_memory.WEAK_VALUE_POLICY if self.weak_values else term_memory.POLICY}
        self.report['identity'] = self.identity
        self.report['source_receipt_sha256'] = v7.digest(self.cache/'receipt.json')

    def emit(self, dest, inputs, hashes, expected_sha=None, *, negative=False):
        dest.mkdir(parents=True, exist_ok=False)
        require(set(inputs) == set(hashes), 'control inventory mismatch')
        with tempfile.TemporaryDirectory(prefix='sid03-compact-control-') as td:
            scratch = Path(td)
            for n,p in inputs.items():
                require(Path(n).name == n and v7.digest(p) == hashes[n], 'control input hash mismatch: '+n)
                shutil.copyfile(p, scratch/n)
            record = {'stages':{}}
            row = bake.budget_stage(dest, record, 'BEND_TO_C', [*self.command,'program.bend','-o','program.c'],
                                    cwd=scratch, env=self.env, budget=self.budget)
            c = scratch/'program.c'
            for n,h in hashes.items():
                require(v7.digest(scratch/n) == h, 'control input changed: '+n)
            if negative:
                err = (dest/'BEND_TO_C.stderr.log').read_text(encoding='utf8', errors='replace')
                require(row['status']=='FAILED' and row['exit_code'] not in (None,0) and
                        'consumed more than once' in err and not c.exists(), 'compact emitter failed ownership rejection control')
                return {'status':'PASS','stage':row,'rejected_duplicate_ownership':True}
            require(row['status']=='PASS' and c.is_file(), 'compact control emission '+row['status'])
            require(v7.digest(c)==expected_sha, 'compact control C differs from stock')
            shutil.copyfile(c, dest/'program.c')
            profile = fixed_point(dest/'BEND_TO_C.stderr.log')
            require(any(x['event']=='TERM_MEMORY' and x.get('gc_requested') is True
                        for x in profile['profile']), 'SID03C term-memory telemetry missing')
            return {'status':'PASS','stage':row,'c_sha256':expected_sha,'byte_identical':True, **profile}

    def qualify(self, campaign):
        try:
            self.prepare()
            # The preceding scheduler and concurrent stages have executed and
            # checked both positive and negative controls with stock Bend.
            # Compare their exact monolithic and bridge-bearing emitted C.
            for name in ('scheduler','concurrent'):
                base = campaign/name/'monolithic'; d = base/'input'; r = v7.read(base/'report.json')
                require(r['status']=='PROBE_DIFFERENTIAL_PASS', 'missing executed stock control: '+name)
                hashes = {'program.bend':r['source_sha256'], **r['runtime_sha256']}
                require(v7.digest(d/'program.c')==r['c_sha256'], 'stock control C drift')
                row = self.emit(self.folder/(name+'-monolithic'), {n:d/n for n in hashes}, hashes, r['c_sha256'])
                self.report['comparisons'].append({'control':name+'-monolithic',**row})
                atomic_json(self.certificate,self.report)
            m = v7.read(campaign/'concurrent/manifest.json')
            for p in m['parts']:
                d = campaign/'concurrent'/f'part{p["id"]:03}';r=v7.read(d/'build.json')
                require(r['status']=='PASS' and 'native_emitter' not in r['recipe'], 'stock bridge reference unavailable')
                hashes={'program.bend':p['source_sha256'],**p['asset_sha256']}
                require(v7.digest(d/'program.c')==r['c_sha256'], 'stock bridge C drift')
                row=self.emit(self.folder/f'concurrent-part{p["id"]:03}', {n:d/n for n in hashes},hashes,r['c_sha256'])
                self.report['comparisons'].append({'control':f'concurrent-part{p["id"]:03}',**row})
                atomic_json(self.certificate,self.report)
            bad=self.folder/'invalid.bend'
            bad.write_text('import Base\n\ndef bad(x: U32) -> U32:\n  U32.add(x,x)\n\ndef main() -> U32:\n  bad(7)\n',encoding='utf8')
            self.report['negative']=self.emit(self.folder/'negative',{'program.bend':bad},{'program.bend':v7.digest(bad)},negative=True)
            require(inventory(self.scratch)==self.files, 'candidate tool changed during controls')
            self.report['status']=v9.GOOD
        except Exception as exc:
            self.report.update(status='FAILED',diagnostic=f'{type(exc).__name__}: {exc}')
        atomic_json(self.certificate,self.report)
        return {**self.report, 'status':'PASS' if self.report['status']==v9.GOOD else self.report['status'],
                'certificate':str(self.certificate)}

    def bind(self, manifest):
        require(self.report['status']==v9.GOOD and v7.read(self.certificate)==self.report,
                'compact emitter requires completed fresh controls')
        # The V9 emitter binds each generated plan; no historical SLH C oracle
        # or whole-service certification is synthesized for untested components.
        return v9.Emitter(self.command,self.identity,self.files,self.scratch,manifest,self.certificate,{})
