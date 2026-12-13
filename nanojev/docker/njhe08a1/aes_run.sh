#!/bin/bash
set -euo pipefail
peak() { for f in /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory/memory.max_usage_in_bytes; do if [ -r "$f" ]; then cat "$f" > /out/container-peak-bytes.txt; break; fi; done; }
trap peak EXIT
export RAYON_NUM_THREADS=4
cd /tmp
 git clone --depth 1 https://github.com/fhe-benchmarking/transciphering.git aes
cd aes
if [ -n "${NJHE_REVISION:-}" ]; then git fetch --depth 1 origin "$NJHE_REVISION"; git checkout --detach FETCH_HEAD; test "$(git rev-parse HEAD)" = "$NJHE_REVISION"; fi
git rev-parse HEAD > /out/upstream-commit.txt
cd submission
bins=(client_key_generation client_encode_encrypt server_encrypted_aes_decryption client_decrypt_decode_aes_decryption client_postprocess_aes_decryption)
args=(); for bin in "${bins[@]}"; do args+=(--bin "$bin"); done
locked=(); if [ -f Cargo.lock ]; then locked=(--locked); fi
cargo build --release "${locked[@]}" "${args[@]}"
B="$PWD/target/release"
[ ! -f Cargo.lock ] || sha256sum Cargo.lock > /out/dependencies.sha256
mkdir -p /tmp/client/datasets/medium /tmp/client/io/medium/{public_keys,secret_keys,ciphertexts_upload} /tmp/worker/datasets/medium /tmp/worker/io/medium/{public_keys,ciphertexts_upload}
cp /out/aes_key.hex /tmp/client/datasets/medium/
# Times are raw wall time; setup and verifier are NOT worker conversion.
phase() { local name="$1"; shift; local before=$(date +%s%N); echo "NJHE AES $name"; "$@"; local after=$(date +%s%N); echo "$name $((after-before))" >> /out/timing-ns.txt; }
cd /tmp/client
phase keygen "$B/client_key_generation" 2
phase encrypted_key "$B/client_encode_encrypt" 2
# Transfer only public and encrypted key material into worker cwd.
mv io/medium/public_keys/*.bin /tmp/worker/io/medium/public_keys/
mv io/medium/ciphertexts_upload/trans_key.bin /tmp/worker/io/medium/ciphertexts_upload/
find /tmp/worker/io/medium -type f -printf '%s\n' | awk '{s+=$1} END{printf "%.0f\n",s}' > /out/setup-bytes.txt
# Explicit binary request frame IV || CTR ciphertext. No clear payload on worker path.
dd if=/out/request.bin bs=1 count=16 status=none | od -An -v -tx1 | tr -d ' \n' > /tmp/worker/datasets/medium/aes_iv.hex
dd if=/out/request.bin bs=1 skip=16 status=none | od -An -v -tx1 | tr -d ' \n' > /tmp/worker/datasets/medium/db.hex
cd /tmp/worker
phase worker "$B/server_encrypted_aes_decryption" 2
stat -c %s io/medium/ciphertext_aes_download/result.bin > /out/internal-bytes.txt
mkdir -p /tmp/client/io/medium/ciphertext_aes_download
mv io/medium/ciphertext_aes_download/result.bin /tmp/client/io/medium/ciphertext_aes_download/
cd /tmp/client
phase verify_decrypt "$B/client_decrypt_decode_aes_decryption" 2
phase verify_decode "$B/client_postprocess_aes_decryption" 2
cp io/medium/result_aes.txt /out/recovered-u16.txt
