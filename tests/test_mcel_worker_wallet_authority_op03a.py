"""OP03A: wallet operations can run without authored DOM elements."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_wallet_authority_without_dom_bindings():
    node = shutil.which('node')
    if node is None:
        pytest.skip('Node.js required for wallet authority smoke')
    result = subprocess.run([node, str(ROOT / 'tests/mcel_worker_wallet_authority_op03a.cjs')],
                            cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, (f'Expected exit 0, got {result.returncode}\n'
                                    f'STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}')
    assert 'OP03A authority smoke PASS' in result.stdout, result.stdout
