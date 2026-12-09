"""Explicit, fail-closed non-Temporal Stable Hub compilation profile.

Not a Temporal implementation. Only the already-declared exclusion from the
B03 campaign is represented. Startup refuses a configured Temporal address
before initializing any production service state; the excluded constructor
and methods also refuse invocation. Default compilation remains unrestricted
and rejects the actual unimplemented Temporal dependency.
"""
import ast
import hashlib
from .syntax import TranslationError

PATH='main_computer/stable_hub_temporal.py'
SOURCE_SHA256='91953c02048113f60300cc00d398b22f878000cdbf98615bf4e335cecdf932d9'


def lower(tree,path,source):
    if path.replace('\\','/').removeprefix('./')!=PATH:return tree
    if hashlib.sha256(source.encode('utf8')).hexdigest()!=SOURCE_SHA256:
        raise TranslationError('excluded Temporal module changed; profile review required',source=path)
    retained=[n for n in tree.body if isinstance(n,ast.ImportFrom) and n.module=='__future__' or isinstance(n,ast.Import) and len(n.names)==1 and n.names[0].name=='os' or isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in ('TemporalLifecycleUnavailable','temporal_address')]
    # Explicit rejection, never a successful no-op or false readiness witness.
    refusal=ast.parse('''class StableHubTemporalRuntime:
    def __init__(self, *, address, namespace, store):
        raise TemporalLifecycleUnavailable("Temporal excluded from native deployment profile")
    def require_ready(self):
        raise TemporalLifecycleUnavailable("Temporal excluded from native deployment profile")
    @property
    def is_ready(self):
        raise TemporalLifecycleUnavailable("Temporal excluded from native deployment profile")
    def close(self):
        raise TemporalLifecycleUnavailable("Temporal excluded from native deployment profile")
''').body[0]
    retained.append(refusal);tree.body=retained
    return ast.fix_missing_locations(tree)
