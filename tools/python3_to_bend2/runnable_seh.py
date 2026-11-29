"""Explicit, source-pinned native SEH backend.

This is the previously accepted specialized lowering, not a fallback for the
whole-module compiler. Success requires a fresh native image, proof kernel
verdict, runtime inventory and two isolated wire differential groups. Nothing
is published or installed in a production deployment.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import uuid

from .deployment import SEH_ENTRY, SEH_DOCKERFILE, stage_seh
from .production_build import build_live
from .production_policy import check_context
from .seh_docker import Docker, discover, stage_reference, toolchain_run, hashes
from .seh_replacement_docker import (
    DIRECTORY, PROBE_FILES, RESOURCE_ARGS, case_run, classify, image_contract,
)
from . import native_execution as native
from .proof_gate import version_ready
from .syntax import TranslationError

# LF-normalized fingerprints of the source and generated context corresponding
# to production acceptance ec6e2074fed445cc. New service versions must be
# explicitly reviewed; no arbitrary Python changes are silently ignored.
SOURCE_PINS = {
    'main_computer/seh/__init__.py': 'e1e8a4f8d8ae0d6fdd731372b721d6682b4023171e9d386c87c45c8cefa50055',
    SEH_ENTRY: '0f103055e221477110b2ae9162236561450ee18efe46c541cf580f0c36a58d12',
    'main_computer/seh/stream_writer.py': '724bef6def9f25e6d9edb1960aaa2c2d03b800d90edac5bc3d0f94d154e5b6c1',
    'main_computer/slh/authenticator.py': 'cf6cd22975c2346d9dc9e0d9d02194d0f0e04312aca1ae7a6a7a61ded90dbc74',
    'main_computer/seh/proof.py': '0b5203ba45ce6b785cdcb78b5771e0991f502c16ba04333ee71736bf35dc90bc',
    SEH_DOCKERFILE: 'a043e2f82c6f14359550eb908d18ecba98719a7f3f7f823e254076ff9bf39079',
}
CONTEXT_PINS = {
    'PROOF.bend': '5905ceb75939c3e950c7171f6ecb3abba156b0e421c0f9f465c14dffac0afec5',
    'service.bend': '2cec855866b5dcf564c90199189517337d97bfa1c130336aa3a68c74cf160be0',
    'bakeoff_effects.c': '5156602d2381f2e4c70c2bc0ffd783b9120a2cf29d4c0e15db6630d310f959f0',
    'bakeoff_effects.js': 'aeaff4e204ceebc2a5dc834e388ac7f2d5414801434c94cbb5b82df6370d1aed',
    'native_crypto.c': '30438ab7c63d46977ee3b7cb3fbe9de8a5f5b19d576ab5b3563de967886fbc58',
    'parity_effects.c': '059c87f4eadefb193ce53bb17286cb61849e4840c1df8e8306b3e42b8a04948d',
    'parity_effects.js': 'e0d6f9154b7336ef26b833db560a3795707fb1a32516ec3a2eb619c2e7c77d0b',
    'policy_source.py': 'd3a51521026e0c147fc71e4acc06500f9a8cd202012a1267a7b959dcf183e41e',
}
SMOKE_CASES = ('unbound', 'regression')


def require_pins(root, pins):
    for rel, expected in pins.items():
        path = root / rel
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
            raise TranslationError('missing or unsafe pinned input', source=rel)
        observed = hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
        if observed != expected:
            raise TranslationError('reviewed SEH backend source drift; general translation is not available', source=rel)


def build_runnable(entry, folder, *, root, args):
    folder = Path(folder).resolve(); folder.mkdir(parents=True, exist_ok=False)
    report = dict(schema='py3-bend2.native-seh-candidate.v1', status='FAILED',
                  backend='seh-policy', backend_scope='SOURCE_PINNED_SPECIALIZED_LOWERING',
                  general_whole_module_translation='NOT_ESTABLISHED',
                  semantic_preservation='NOT_PROVED', whole_service_proof='NOT_ESTABLISHED',
                  production_promotion=False, native_execution='NOT_RUN',
                  service_builds=[], smoke_cases=[], source_integrity='NOT_CHECKED')
    docker = Docker(args.docker, uuid.uuid4().hex[:16], args.timeout)
    tag = f'py3-bend2-seh-runnable:{docker.token}'
    tagged = False
    protected = None; before = None
    try:
        if root is None:
            raise TranslationError('seh-policy requires --project-root')
        root = Path(root).resolve()
        if Path(entry).resolve() != root / SEH_ENTRY:
            raise TranslationError('seh-policy is restricted to '+SEH_ENTRY)
        if args.deployment == 'repository' or args.show_return or args.gc_threshold != 8:
            raise TranslationError('seh-policy requires the reviewed deployment and default compiler options')
        require_pins(root, SOURCE_PINS)
        with stage_seh(root) as (_, manifest, original_check):
            report['deployment'] = manifest
            service = next(s for s in discover(root) if s.name == 'seh')
            protected = set(service.required) | set(service.modules) | set(SOURCE_PINS) | {'tools/seh_control/git_deployment.py'}
            protected |= {p.relative_to(root).as_posix() for p in (root/'tools/python3_to_bend2').iterdir()
                          if p.is_file() and p.suffix in ('.py','.bend','.c','.h')}
            before = hashes(root, protected); report['source_sha256'] = before
            pre = native.preflight(args.bend, wsl=args.wsl)
            report['toolchain'] = pre.detail
            if not version_ready(pre, wsl=args.wsl):
                raise TranslationError('Bend 2.0.40 kernel unavailable: '+pre.detail)
            docker.call('info', '--format', '{{.ServerVersion}}', timeout=30)
            with tempfile.TemporaryDirectory(prefix='seh-runnable-') as tmp:
                work = Path(tmp)
                container, report['bend_version'] = toolchain_run(
                    docker, work, args.toolchain_image, '2.0.40', root=root, report=report)
                if report['dependency_gate'] != 'PASS' or report['bend_version'] != 'bend 2.0.40':
                    raise TranslationError('native toolchain dependency or version gate failed')
                base = docker.call('inspect', '--format', '{{.Config.Image}}', container).stdout.strip()
                if not base:
                    raise TranslationError('toolchain image missing')
                candidate = build_live(docker, work, base, (), report, root=root, folder=folder, args=args)
                if not candidate:
                    raise TranslationError(report['service_builds'][-1].get('detail', 'native candidate build failed'))
                context = folder/'candidate'; record = report['policy_linkage']
                check_context(context, record)
                require_pins(context, CONTEXT_PINS)
                if report['policy_kernel']['status'] != 'KERNEL_VERIFIED':
                    raise TranslationError('policy proof gate failed')
                report['image_contract'] = image_contract(docker, candidate)
                if report['image_contract']['status'] != 'VERIFIED':
                    raise TranslationError('native image contract failed')
                # Independently execute the original Python server, exclusively
                # as the oracle. Candidate image contains no Python runtime.
                ref_context = work/'reference'; ref_context.mkdir()
                stage_reference(root, service, ref_context)
                reference = docker.build(ref_context, 'reference', ref_context/SEH_DOCKERFILE)
                source = '\n'.join((DIRECTORY/p).read_text(encoding='utf-8') for p in (*PROBE_FILES, 'seh_replacement_probe.py'))
                for case in SMOKE_CASES:
                    row = {'name': case}; report['smoke_cases'].append(row)
                    row['reference'] = case_run(docker, reference, reference, source, case, 0, 'reference')
                    row['candidate'] = case_run(docker, reference, candidate, source, case, 0, 'candidate')
                    row['status'] = classify(row)
                    print('PY_BEND_SEH_SMOKE', case, row['status'], flush=True)
                    if row['status'] != 'VERIFIED':
                        raise TranslationError('SEH smoke differential failed: '+case)
                original_check(); check_context(context, record); require_pins(context, CONTEXT_PINS)
                if before != hashes(root, protected):
                    raise TranslationError('source changed during build')
                binary = folder/report['policy_artifact']['binary_file']
                if hashlib.sha256(binary.read_bytes()).hexdigest() != report['policy_artifact']['binary_sha256']:
                    raise TranslationError('retained executable changed during build')
                docker.call('image', 'tag', candidate, tag); tagged = True
                if docker.call('image','inspect','--format','{{.Id}}',tag).stdout.strip() != candidate:
                    raise TranslationError('retained image identity mismatch')
        report.update(status='NATIVE_SEH_CANDIDATE_VERIFIED', native_execution='VERIFIED_SMOKE_SUBSET',
                      source_integrity='PASS', image=tag, image_id=candidate,
                      binary_file=binary.name, binary_sha256=report['policy_artifact']['binary_sha256'],
                      smoke_scope='UNBOUND_AND_40_OBSERVATION_REGRESSION_ONLY')
    except Exception as exc:
        report.update(status='FAILED', error=f'{type(exc).__name__}: {exc}')
    finally:
        report['cleanup_errors'] = docker.cleanup()
        if before is not None:
            try:
                report['source_integrity'] = 'PASS' if before == hashes(root, protected) else 'FAIL'
            except Exception:
                report['source_integrity'] = 'FAIL'
        if report['cleanup_errors'] or report['source_integrity'] == 'FAIL':
            report.update(status='FAILED', error=report.get('error', 'cleanup or source integrity gate failed'))
        if report['status'] != 'NATIVE_SEH_CANDIDATE_VERIFIED':
            if tagged:
                try:
                    docker.call('image','rm',tag,timeout=30)
                except Exception as exc:
                    report['cleanup_errors'].append(str(exc))
            report.pop('image', None); report.pop('image_id', None)
            report.pop('binary_file', None); report.pop('binary_sha256', None)
        (folder/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    return report
