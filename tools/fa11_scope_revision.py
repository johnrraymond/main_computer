"""Exact acceptance-only FA11 transition; preserve original receipt bytes."""
HELPER='tools/fa11_scope_revision.py'
BEFORE={'tools/fa06_fa08_acceptance.py': '87165d8eef9a4912ed9af6429db1411ed977399f73adc536a6935f6ca7eacc1b', 'tests/test_fa06_fa08_acceptance.py': '959a508650bb6dc12d0c7cb83c76c1722fe2a34554a1039c5ed692fc801df31f'}
AFTER={'tools/fa06_fa08_acceptance.py': '151834dabab3d68f3fab4de82301dc3755f326551eb65f4abf99727063bd159d', 'tests/test_fa06_fa08_acceptance.py': '4375677fc85a8e194bd9b593316742245f3b85d4673ed076e3c4e586a2c486d4'}

def previous_manifest(current):
    if HELPER not in current or any(current.get(k)!=v for k,v in AFTER.items()):
        return None
    old=dict(current);old.pop(HELPER);old.update(BEFORE)
    return old
