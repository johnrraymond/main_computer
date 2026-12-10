from main_computer.mcel_worker_application import compile_worker_application

def test_worker_consequential_ops_are_explicit():
    ir, _ = compile_worker_application()
    intents = {x['id']: x for x in ir['intents']}
    for name in ('select-destination', 'disconnect', 'save-policy', 'save-slh-target', 'request-enrollment'):
        assert intents['intent:' + name]['risk'] == 'consequential'
        assert intents['intent:' + name]['confirmationRequired'] is True
    capabilities = {cap['id']: cap for cap in ir['capabilities']}
    observer = capabilities['capability:worker-observer']
    assert observer['risk'] == 'external-read'
    assert all(op['risk'] == 'external-read' and not op['inputs'] for op in observer['operations'])
    for name, operations in {
        'worker-destination-control': {'select': {'network', 'requestedRing'}, 'disconnect': set(), 'retry': set()},
        'worker-policy-control': {'save': {'sellerEnabled', 'availabilityMode'}},
        'worker-slh-target-control': {'save': {'hubUrl'}},
        'worker-enrollment': {'request': {'deviceId', 'transport', 'endpoint'}, 'status': {'deviceId', 'transport', 'endpoint'}},
    }.items():
        assert {op['name']: set(op['inputs']) for op in capabilities['capability:' + name]['operations']} == operations
