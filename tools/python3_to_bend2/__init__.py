"""Translate the supported Python 3 subset into native Bend 2 source."""
import ast

from .numeric import Compiler as PureCompiler
from .effects import EffectCompiler, uses_effects
from .json_runtime import JsonCompiler, uses_runtime_json
from .syntax import TranslationError

__all__ = ['Compiler', 'TranslationError', 'translate', 'translate_project']


class Compiler:
    """Dispatch to the pure or explicit-IO lowering backend."""

    def __init__(self, source: str, source_name: str = '<input>', *,
                 show_return: bool = False, threshold: int = 8):
        from .module_state import lower as lower_module_state
        source = lower_module_state(source, source_name)
        tree = ast.parse(source, filename=source_name)
        from .unified import UnifiedCompiler, eligible, multiple_decodes, helper_decode
        from .native_scalar import uses_scalar
        if uses_scalar(tree) or (uses_effects(tree) and eligible(tree)) or multiple_decodes(tree) or helper_decode(tree):
            self.backend = UnifiedCompiler(tree, source_name, show_return=show_return, threshold=threshold)
        elif uses_runtime_json(tree):
            self.backend = JsonCompiler(tree, source_name, show_return=show_return, threshold=threshold)
        elif uses_effects(tree):
            self.backend = EffectCompiler(tree, source_name, show_return=show_return)
        else:
            self.backend = PureCompiler(source, source_name, show_return=show_return,
                                        threshold=threshold)

    def compile(self) -> str:
        return self.backend.compile()


def translate(source: str, filename: str = '<input>', *, show_return: bool = False,
              gc_threshold: int = 8) -> str:
    """Emit Bend source; successful emission does not certify native execution."""
    return Compiler(source, filename, show_return=show_return,
                    threshold=gc_threshold).compile()


def translate_project(entry, root, *, show_return=False, gc_threshold=8):
    """Link a closed source project and emit native Bend via the normal compiler."""
    from .project import ProjectLinker
    linker = ProjectLinker(root, entry)
    source = linker.flatten()
    code = translate(source, str(linker.entry), show_return=show_return, gc_threshold=gc_threshold)
    linker.check_unchanged()
    return code
