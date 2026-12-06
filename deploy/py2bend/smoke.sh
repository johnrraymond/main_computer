#!/bin/sh
set -eu
unset BENDTT
[ "$(bend version)" = 'bend 2.0.40' ]
lean --version | grep -F 'version 4.34.0,'
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp /opt/py2bend/fixtures/* "$work/"
cd "$work"
# Lean's bundled clang is private to Lean/leanc. Bend needs the full system
# C toolchain, with its resource headers and system development libraries.
[ "${CC:-}" = /usr/bin/clang-19 ]
[ "$(readlink -f "$(command -v clang)")" = "$(readlink -f "$CC")" ]
"$CC" --version | grep -E 'clang version 19\.'
resource_dir=$("$CC" -print-resource-dir)
test -f "$resource_dir/include/stdbool.h"
printf 'PY2BEND_NATIVE_CC %s resource-dir=%s\n' "$CC" "$resource_dir"
cat > headers.c <<'C'
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <openssl/evp.h>
#include <json-c/json.h>
#include <curl/curl.h>
#include <gmp.h>
int main(void) {
    bool ok = EVP_sha256() != NULL && curl_version() != NULL;
    struct json_object *j = json_object_new_boolean(ok);
    mpz_t n;
    mpz_init_set_ui(n, 1);
    ok = ok && j != NULL && mpz_cmp_ui(n, 1) == 0;
    if (j) json_object_put(j);
    mpz_clear(n);
    return ok ? 0 : 1;
}
C
"$CC" headers.c -lcrypto -lssl -ljson-c -lcurl -lgmp -o headers
./headers
printf 'PY2BEND_NATIVE_CC_PREFLIGHT_PASS\n'
# Both an actual Lean theorem and a true/false BendTT proof are required.
lean kernel.lean > lean.out 2> lean.err
[ ! -s lean.err ]
if grep -Ei 'sorry|warning|error' lean.out; then exit 1; fi
bend positive.bend --verdict > positive.out 2> positive.err
[ "$(cat positive.out)" = 'ALL PROOFS CHECK' ]
[ ! -s positive.err ]
if bend negative.bend --verdict > negative.out 2> negative.err; then
    echo PY2BEND_NEGATIVE_CONTROL_ACCEPTED >&2; exit 1
fi
cat negative.out negative.err > negative.log
grep -F 'SOME PROOFS FAIL' negative.log
grep -F 'expected' negative.log
grep -F 'observed' negative.log
if grep -Ei 'BendTT infrastructure:|kernel mismatch|out of fuel|not found|cannot find|@unsafe|foreign effects' negative.log; then exit 1; fi
bend execution.bend -o proof-native
test -x proof-native
./proof-native > actual.txt
cmp expected.txt actual.txt
# Existing decoder/numeric compiler outputs exercise the actual cached packages.
for stem in decoder numeric; do
    bend "$stem.bend" -o "$stem-native"
    test -x "$stem-native"
done
python -c 'from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; from websockets.sync.client import connect; Ed25519PrivateKey.generate()'
printf 'PY2BEND_DOCKER_TOOLCHAIN_SMOKE_PASS\n'
