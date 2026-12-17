"""Existing SLH signing identity lifecycle, independent of connector CLI."""
from __future__ import annotations
import base64
import os
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from .storage import secure_machine_state_dir, secure_private_state_file


def service_identity(state_dir:Path, *, create=False, directory_protector=None):
    root=Path(state_dir)
    file=root/'seh-service-signing-key.pem'
    if not file.exists():
        if not create:
            raise FileNotFoundError('SEH identity not initialized; run identity first')
        # Empty-state bootstrap must be secure before writing a single key.
        # Do not generate a new relay identity into an established SLH state.
        if root.exists() and any(root.iterdir()):
            raise RuntimeError('SLH_STATE_NOT_FRESH: refusing to generate a missing signing key alongside existing state')
        # The resident SLH supplies its selected machine-state protector here.
        # Direct CLI use retains the production protector.
        if directory_protector:
            directory_protector(root)
        else:
            secure_machine_state_dir(root)
        private=ec.generate_private_key(ec.SECP256R1())
        bits=private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption())
        fd=os.open(file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as out:
            out.write(bits)
            out.flush()
            os.fsync(out.fileno())
        # The bootstrap is not accepted until this file has its OWN ACL and can
        # be read again by the same account. No SQL/database is involved.
        try:
            secure_private_state_file(file)
        except BaseException:
            # This path did not exist on entry (O_EXCL); never leave a new,
            # unverified private key as an apparently initialized identity.
            file.unlink(missing_ok=True)
            raise
    private=serialization.load_pem_private_key(file.read_bytes(),password=None)
    if not isinstance(private, ec.EllipticCurvePrivateKey) or not isinstance(private.curve, ec.SECP256R1):
        raise ValueError('SEH identity must be P-256')
    public=private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    return private,base64.b64encode(public).decode('ascii')
