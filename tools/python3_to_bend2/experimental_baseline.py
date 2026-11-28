"""Pinned SEH experimental comparator; never a deployment selection.

The reference run verified the primary-only 40-observation relay. It did not
certify production parity or meet every performance target.
"""
import hashlib
from .bakeoff_lowering import BASELINE_SHA, lower_variant

NAME = 'native_combined'
POLICY = 'event_ready'
EVIDENCE_RUN = '2e19bfc79f694080'
GENERATED_SHA = '65d434639d40bed786e125bd182e43d99ae63afce23fb14409c67a4afc2a6bfe'
# Generated effects are pinned as well as Bend source. Text is normalized to
# LF so Docker context creation on Windows does not change the fingerprint.
RUNTIME_SHA = {
    'bakeoff_effects.c': '5156602d2381f2e4c70c2bc0ffd783b9120a2cf29d4c0e15db6630d310f959f0',
    'bakeoff_effects.js': 'aeaff4e204ceebc2a5dc834e388ac7f2d5414801434c94cbb5b82df6370d1aed',
    'native_crypto.c': '30438ab7c63d46977ee3b7cb3fbe9de8a5f5b19d576ab5b3563de967886fbc58',
}


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def lower_experimental_baseline(historical):
    if digest(historical) != BASELINE_SHA:
        raise ValueError('historical control source drift')
    code = lower_variant(historical, POLICY, True, True)
    if digest(code) != GENERATED_SHA:
        raise ValueError('experimental baseline source drift')
    return code


def verify_experimental_runtime(context):
    actual = {name: digest((context / name).read_text(encoding='utf-8')) for name in RUNTIME_SHA}
    if actual != RUNTIME_SHA:
        raise ValueError('experimental baseline native runtime drift')
    return actual


def baseline_record():
    return {'variant': NAME, 'policy': POLICY, 'native_receive': True,
            'native_base64': True, 'evidence_run': EVIDENCE_RUN,
            'generated_sha256': GENERATED_SHA, 'historical_control_sha256': BASELINE_SHA,
            'runtime_sha256': dict(RUNTIME_SHA), 'bend_version': 'bend 2.0.40',
            'scope': 'EXPERIMENTAL_PRIMARY_ONLY_NOT_DEPLOYABLE',
            'selection': 'EXPLICIT_EXPERIMENTAL_BASELINE', 'production_promotion': False}
