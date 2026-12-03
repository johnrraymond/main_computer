"""Link the original closed value compiler's library artifact into object programs.

No Python execution at runtime. The single immutable library shares PyInt
with the object runtime. The probe entry is discarded only after verifying
that it is the compiler-generated, zero-case entry, not an application body.
"""
import re


def library_declarations(code,*,require_export=True):
    if not code.startswith('import Base\n'):
        raise ValueError('unexpected immutable library prelude')
    headers=list(re.finditer(r'(?m)^(?:@unsafe )?def [A-Za-z_][\w.]*\(|^type [A-Za-z_]\w* is Data:',code))
    pieces=[];main_count=0
    for i,match in enumerate(headers):
        block=code[match.start():headers[i+1].start() if i+1<len(headers) else len(code)]
        if block.startswith('def main('):
            if block.strip()!='def main() -> IO(Unit):\n  do IO<Unit>:\n    return Unit{}':
                raise ValueError('immutable library must have empty probe entry')
            main_count+=1
        else:pieces.append(block)
    if main_count!=1 or require_export and not any(b.startswith('def DExport.') for b in pieces):raise ValueError('invalid immutable library artifact')
    return '\n'.join(pieces)


def decimal_declarations():
    """Emit the shared immutable runtime alone for stateful Decimal users."""
    from .value_module import Compiler
    source='from __future__ import annotations\nfrom decimal import Decimal\ndef _runtime_decimal(value):\n    return Decimal(value)\n'
    return library_declarations(Compiler(source,'<decimal-runtime>').compile(cases=[]),require_export=False)
