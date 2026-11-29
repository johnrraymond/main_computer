"""Explicit WSL setup of the pinned compiler, proof kernel and C model checker.

Installation is separate from proof checking: normal verification never downloads
an installer or silently changes the compiler. The upstream kernel builds itself
from the installed Bend distribution on its first real --verdict invocation.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import re

from . import cbmc_container

from . import native_execution as native
from .proof_gate import verdict, without_launcher_warning

# Published SHA-256 values from the v2.0.40 GitHub release assets.
_INSTALL = r'''set -eu
compiler=$1
export PATH="$HOME/.elan/bin:$PATH"
if [ "$compiler" = bend ] && ! command -v bend >/dev/null 2>&1; then
    if [ -x "$HOME/.bend/bin/bend" ]; then
        compiler="$HOME/.bend/bin/bend"
    elif [ -x "$HOME/.bend/py3-bend2/2.0.40/bin/bend" ]; then
        compiler="$HOME/.bend/py3-bend2/2.0.40/bin/bend"
    else
        case "$(uname -m)" in
            x86_64) arch=x64; hash=c9ff8d67bd903fb6ad9a26b43d8a62c01021de82a44d55ce4a3dcd4732113d6b ;;
            aarch64|arm64) arch=arm64; hash=2f42a6fa34ecdaa71ae105e5fa734f9a07e129d333e45448ab6d2ff03a837570 ;;
            *) echo BEND_INSTALL_UNSUPPORTED_ARCH >&2; exit 1 ;;
        esac
        parent="$HOME/.bend/py3-bend2"
        dest="$parent/2.0.40"
        mkdir -p "$parent"
        if [ -e "$dest" ]; then echo BEND_INSTALL_INCOMPLETE_EXISTING_DIRECTORY >&2; exit 1; fi
        work=$(mktemp -d "$parent/.install.XXXXXXXX")
        trap 'rm -rf -- "$work"' EXIT
        file="bend-2.0.40-linux-$arch.tar.gz"
        echo BEND_INSTALL downloading-pinned-compiler
        curl -fSL --retry 2 "https://github.com/bendlang/bend/releases/download/v2.0.40/$file" -o "$work/$file"
        printf '%s  %s\n' "$hash" "$work/$file" | sha256sum -c -
        mkdir "$work/extracted"
        tar -xzf "$work/$file" -C "$work/extracted" --no-same-owner --no-same-permissions
        root="$work/extracted"
        if [ ! -x "$root/bin/bend" ]; then
            set -- "$root"/*/bin/bend
            if [ "$#" != 1 ] || [ ! -x "$1" ]; then echo BEND_INSTALL_ARCHIVE_LAYOUT_INVALID >&2; exit 1; fi
            root=$(dirname "$(dirname "$1")")
        fi
        test -f "$root/bend2/bendtt.lean"
        test "$("$root/bin/bend" version)" = 'bend 2.0.40'
        # Keep the complete upstream layout; never replace an existing install.
        mv -T -n "$root" "$dest"
        compiler="$dest/bin/bend"
        rm -rf -- "$work"
        trap - EXIT
    fi
fi
if ! command -v "$compiler" >/dev/null 2>&1; then echo BEND_INSTALL_COMPILER_NOT_FOUND >&2; exit 1; fi
actual=$("$compiler" version)
if [ "$actual" != 'bend 2.0.40' ]; then
    printf 'BEND_INSTALL_VERSION_MISMATCH: %s (existing compiler preserved)\n' "$actual" >&2
    exit 1
fi
printf 'BEND_INSTALL compiler %s\n' "$actual"
lean_bin="$HOME/.elan/toolchains/leanprover--lean4---v4.34.0/bin"
if [ ! -x "$lean_bin/lean" ] || [ ! -x "$lean_bin/leanc" ]; then
    if ! command -v elan >/dev/null 2>&1; then
        work_lean=$(mktemp -d)
        trap 'rm -rf -- "$work_lean"' EXIT
        echo BEND_INSTALL downloading-elan
        curl -fSL --retry 2 https://elan.lean-lang.org/elan-init.sh -o "$work_lean/elan-init.sh"
        sh "$work_lean/elan-init.sh" -y --default-toolchain none --no-modify-path
        rm -rf -- "$work_lean"
        trap - EXIT
    fi
    echo BEND_INSTALL installing-lean-4.34.0
    elan toolchain install leanprover/lean4:v4.34.0
fi
# Match the exact toolchain path used by the pinned BendTT builder.
test -x "$lean_bin/lean"
test -x "$lean_bin/leanc"
lean_version=$("$lean_bin/lean" --version)
case "$lean_version" in
    'Lean (version 4.34.0,'*|'Lean (version 4.34.0)'*) ;;
    *) printf 'BEND_INSTALL_LEAN_VERSION_MISMATCH: %s\n' "$lean_version" >&2; exit 1 ;;
esac
printf 'BEND_INSTALL lean %s\n' "$lean_version"
echo BEND_INSTALL DEPENDENCIES_READY
'''

_CBMC_PROBE_SCRIPT = r'''set -eu
checker=$1
command -v "$checker" >/dev/null 2>&1
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/probe.c"
cd "$work"
"$checker" probe.c --json-ui --bounds-check --pointer-check --signed-overflow-check --unsigned-overflow-check --div-by-zero-check --unwind 4 --unwinding-assertions
'''
_CBMC_POSITIVE = b'''unsigned nondet_uint(void);
int main(void) {
    unsigned x = nondet_uint();
    __CPROVER_assume(x <= 10);
    __CPROVER_assert(x + 1 <= 11, "setup_probe");
    return 0;
}
'''
_CBMC_NEGATIVE = _CBMC_POSITIVE.replace(b'x + 1 <= 11', b'x + 1 <= 10')


def _cbmc_verdict(result, *, negative=False):
    """Require the named assertion to be checked, not only an exit code."""
    try:
        events = json.loads(without_launcher_warning(result.stdout, wsl=True))
        statuses = [event['cProverStatus'] for event in events if 'cProverStatus' in event]
        props = [prop for event in events for prop in event.get('result', [])]
        named = [prop for prop in props if prop.get('description') == 'setup_probe']
        if len(named) != 1:
            return False
        if negative:
            return (result.returncode == 10 and statuses == ['failure'] and
                    named[0].get('status') == 'FAILURE')
        return (result.returncode == 0 and statuses == ['success'] and
                all(prop.get('status') == 'SUCCESS' for prop in props))
    except (ValueError, TypeError, AttributeError):
        return False


def install_cbmc(timeout, docker='docker'):
    try:
        pin = cbmc_container.prepare(docker, timeout)
        version = cbmc_container.run(docker, pin, 'exec cbmc --version', timeout)
        if version.returncode != 0 or not re.match(r'^6\.11\.0(?:\s|$)', version.stdout.strip()):
            print('BEND_INSTALL_CBMC FAILED VERSION_CHECK', version.stdout, version.stderr, flush=True)
            return False
        print('BEND_INSTALL cbmc', version.stdout.strip(), flush=True)
        for negative, source in ((False, _CBMC_POSITIVE), (True, _CBMC_NEGATIVE)):
            result = cbmc_container.run(docker, pin, _CBMC_PROBE_SCRIPT, timeout, source)
            if not _cbmc_verdict(result, negative=negative):
                print(result.stdout.rstrip(), flush=True)
                print(result.stderr.rstrip(), file=sys.stderr, flush=True)
                print('BEND_INSTALL_CBMC FAILED', 'negative-control' if negative else 'positive-control', flush=True)
                return False
        cbmc_container.save_pin(pin)
        print('BEND_INSTALL_CBMC_IMAGE', pin['registry_digest'], pin['image_id'], flush=True)
        print('BEND_INSTALL_CBMC VERIFIED', flush=True)
        return True
    except (cbmc_container.ContainerError, OSError, subprocess.SubprocessError) as error:
        print('BEND_INSTALL_CBMC FAILED', error, flush=True)
        return False


# Deliberately simple, closed proof to isolate kernel availability from our
# translation logic. The full proof smoke remains an independent next stage.
_PROBE = b'''import Base\n\nlaw setup_reflexivity:\n  for +x: Bool\n  {x == x : Bool}\ndef setup_reflexivity(x):\n  {==}\n'''


def main(argv=None):
    parser = argparse.ArgumentParser(description='Install Bend/Lean in WSL and CBMC in Docker.')
    parser.add_argument('--wsl', action='store_true', required=True)
    parser.add_argument('--bend', default='bend')
    parser.add_argument('--docker', default='docker')
    parser.add_argument('--timeout', type=int, default=1800)
    opts = parser.parse_args(argv)
    if opts.timeout <= 0:
        parser.error('--timeout must be positive')
    if sys.platform != 'win32':
        print('BEND_INSTALL_GATE FAILED WSL_ONLY_AVAILABLE_ON_WINDOWS', file=sys.stderr)
        return 2
    try:
        print('BEND_INSTALL BEGIN (WSL Bend/Lean and isolated Docker CBMC; network access may be required)', flush=True)
        result = native._wsl(_INSTALL, opts.bend, timeout=opts.timeout)
        if result.stdout:
            print(result.stdout.rstrip(), flush=True)
        if result.stderr:
            print(result.stderr.rstrip(), file=sys.stderr, flush=True)
        if result.returncode or 'BEND_INSTALL DEPENDENCIES_READY' not in result.stdout.splitlines():
            print('BEND_INSTALL_GATE FAILED')
            return 2
        print('BEND_INSTALL checking-independent-kernel', flush=True)
        # Do not certify a user-supplied BENDTT override as our installed kernel.
        checked = native._wsl('unset BENDTT\n' + native._RUN, opts.bend, '--verdict',
                              source=_PROBE, timeout=opts.timeout)
        status = verdict(checked, wsl=True)
        print('BEND_INSTALL_KERNEL', status)
        if status != 'KERNEL_VERIFIED':
            print(checked.stdout.rstrip())
            print(checked.stderr.rstrip(), file=sys.stderr)
            print('BEND_INSTALL_GATE FAILED')
            return 2
        if not install_cbmc(opts.timeout, opts.docker):
            print('BEND_INSTALL_GATE FAILED')
            return 2
        print('BEND_INSTALL_GATE VERIFIED')
        return 0
    except (OSError, subprocess.SubprocessError) as error:
        print(f'BEND_INSTALL_GATE FAILED {error}', file=sys.stderr)
        return 2
