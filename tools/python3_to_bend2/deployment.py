"""Materialize the reviewed SEH deployment namespace, never execute a Dockerfile.

A changed Dockerfile must be reviewed rather than guessed. The source snapshot
is read-only and its origin is checked again before accepting an output binary.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

from .project import HOST, PASSTHROUGH, literal, main_guard
from .syntax import TranslationError

SEH_ENTRY = 'main_computer/seh/relay.py'
SEH_DOCKERFILE = 'deploy/seh/Dockerfile'
# Reviewed namespace recipe, including CMD, COPY, WORKDIR and generated files.
# Normalize only CRLF for Windows checkouts; all other changes fail closed.
SEH_RECIPE = 'a043e2f82c6f14359550eb908d18ecba98719a7f3f7f823e254076ff9bf39079'
SEH_FILES = (
    'main_computer/seh/__init__.py', SEH_ENTRY,
    'main_computer/seh/stream_writer.py', 'main_computer/slh/authenticator.py',
)
SEH_GENERATED = {
    'main_computer/__init__.py': b'"""Minimal isolated SEH runtime namespace."""\n',
    'main_computer/slh/__init__.py': b'"""SEH shared signature verifier."""\n',
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_inside(root, rel):
    p = root / rel
    if not p.resolve().is_relative_to(root) or not p.is_file():
        raise TranslationError('missing or unsafe deployment input', source=str(p))
    return p.read_bytes()


def select(root, entry, mode):
    if mode not in ('auto', 'repository', 'seh'):
        raise ValueError('unknown deployment mode')
    if mode == 'repository':
        return None
    if entry == root / SEH_ENTRY:
        return 'seh'
    if mode == 'seh':
        raise TranslationError('SEH deployment requires entry '+SEH_ENTRY, source=str(entry))
    return None


@contextmanager
def stage_seh(root):
    """Yield exact copied/generated files and an original-source integrity check."""
    root = Path(root).resolve()
    recipe = read_inside(root, SEH_DOCKERFILE)
    if digest(recipe.replace(b'\r\n', b'\n')) != SEH_RECIPE:
        raise TranslationError('SEH deployment recipe changed; namespace review required', source=SEH_DOCKERFILE)
    originals = {rel: read_inside(root, rel) for rel in SEH_FILES}
    original_hashes = {rel: digest(b) for rel, b in {SEH_DOCKERFILE: recipe, **originals}.items()}
    files = {**originals, **SEH_GENERATED}
    def check():
        for rel, expected in original_hashes.items():
            if digest(read_inside(root, rel)) != expected:
                raise TranslationError('deployment source changed during build', source=rel)
    with TemporaryDirectory(prefix='py-bend-seh-') as tmp:
        stage = Path(tmp)
        for rel, data in files.items():
            p = stage / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        manifest = {'service': 'seh', 'entry_module': 'main_computer.seh.relay',
                    'recipe': SEH_DOCKERFILE, 'original_sha256': original_hashes,
                    'namespace_sha256': {rel: digest(b) for rel,b in files.items()},
                    'generated_initializers': sorted(SEH_GENERATED),
                    'scope': 'REVIEWED_DOCKERFILE_NAMESPACE_ONLY'}
        yield stage, manifest, check
        check()


def audit_namespace(root, entry):
    """Conservative import/site census. Not a claim of per-symbol support.

    Include nested imports and every staged module, even after a linker error.
    No importing of application code, no external package execution.
    """
    root = Path(root).resolve()
    entry = Path(entry).resolve()
    if not entry.is_relative_to(root) or not entry.is_file():
        raise TranslationError('missing namespace entry', source=str(entry))
    index = {}
    for p in sorted(root.rglob('*.py')):
        if not p.resolve().is_relative_to(root):
            raise TranslationError('namespace source outside root', source=str(p))
        name = '.'.join(p.relative_to(root).with_suffix('').parts)
        if name.endswith('.__init__'):
            name = name[:-len('.__init__')]
        if name in index:
            raise TranslationError('ambiguous namespace module '+name, source=str(p))
        index[name] = p
    imports = []
    sites = []
    for name,p in index.items():
        rel = p.relative_to(root).as_posix()
        tree = ast.parse(p.read_bytes(), filename=rel)
        package = name if p.name == '__init__.py' else name.rpartition('.')[0]
        top = set(tree.body)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.Import):
                    targets = [(a.name, None) for a in node.names]
                else:
                    base = node.module or ''
                    if node.level:
                        parts = package.split('.') if package else []
                        base = ('.'.join(parts[:len(parts)-node.level+1]+([base] if base else []))
                                if node.level <= len(parts) else '<invalid-relative-import>')
                    targets = [(base, a.name) for a in node.names]
                for module, member in targets:
                    if module in index or (member and module+'.'+member in index):
                        status = 'LOCAL_DECLARATION_REQUIRES_LINKING'
                    elif module.startswith('main_computer') or module.startswith('<') or (isinstance(node,ast.ImportFrom) and node.level):
                        status = 'MISSING_DEPLOYMENT_MODULE'
                    elif module == '__future__' or module in PASSTHROUGH:
                        status = 'ANNOTATION_OR_COMPILER_DIRECTIVE'
                    elif module in HOST:
                        status = 'PARTIAL_HOST_BACKEND_MEMBER_SUPPORT_UNVERIFIED'
                    else:
                        status = 'NO_PROJECT_LINKER_BINDING'
                    imports.append(dict(path=rel,line=node.lineno,module=module,member=member,status=status,scope='module' if node in top else 'nested'))
            kind = None
            if isinstance(node,(ast.AsyncFunctionDef,ast.Await,ast.AsyncFor,ast.AsyncWith)):
                kind = 'ASYNC_RUNTIME_REQUIRED'
            elif isinstance(node,(ast.Try,ast.TryStar)):
                kind = 'EXCEPTION_UNWINDING_REQUIRES_VERIFICATION'
            elif isinstance(node,ast.With):
                kind = 'CONTEXT_MANAGER_REQUIRES_VERIFICATION'
            elif isinstance(node,(ast.Global,ast.Nonlocal)):
                kind = 'MUTABLE_SCOPE_REQUIRES_LOWERING'
            elif isinstance(node,ast.Call) and ((isinstance(node.func,ast.Name) and node.func.id in ('__import__','eval','exec')) or (isinstance(node.func,ast.Attribute) and node.func.attr in ('import_module','spec_from_file_location'))):
                kind = 'DYNAMIC_EXECUTION_OR_IMPORT'
            elif node in top and isinstance(node,ast.Assign) and (len(node.targets)!=1 or not isinstance(node.targets[0],ast.Name) or literal(node.value) is None):
                kind = 'MODULE_INITIALIZER_REQUIRES_ANALYSIS'
            elif node in top and isinstance(node,ast.If) and not main_guard(node):
                kind = 'MODULE_INITIALIZER_REQUIRES_ANALYSIS'
            if kind:
                sites.append(dict(path=rel,line=node.lineno,kind=kind))
    return {'scope':'STATIC_STAGED_NAMESPACE_INVENTORY_NOT_SEMANTIC_VERIFICATION',
            'modules': sorted(p.relative_to(root).as_posix() for p in index.values()),
            'imports': sorted(imports,key=lambda x:(x['path'],x['line'],x['module'],x['member'] or '')),
            'sites': sorted(sites,key=lambda x:(x['path'],x['line'],x['kind'])),
            'unbound_modules': sorted({x['module'] for x in imports if x['status'] in ('NO_PROJECT_LINKER_BINDING','MISSING_DEPLOYMENT_MODULE')}),
            'whole_program_semantics':'NOT_ESTABLISHED'}
