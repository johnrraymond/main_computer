"""Deferred independent official release checksum authority.

Future provider: a canonical on-chain record binding the Safe Mode sequence/tag
to SHA-256 of the canonical release manifest. No chain, RPC or keys provisioned.
This stub never asserts authentication and never fetches or compares a checksum.
"""

def status():
    return {'status': 'DEFERRED', 'verified': False, 'algorithm': 'sha256',
            'subject': 'official-release-manifest', 'provider': None}


def observe(tag, manifest_sha256):
    return {**status(), 'tag': tag, 'manifest_sha256': manifest_sha256}
