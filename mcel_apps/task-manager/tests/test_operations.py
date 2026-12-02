from main_computer.mcel_semantic_other_apps_host import compile_semantic_app

def test_exact_consequential_operations_and_effect_ownership():
    ir = compile_semantic_app('task-manager')
    expected = {'terminate-process','kill-process','start-server','restart-server','shutdown-server','create-schedule','delete-schedule','run-schedule'}
    mutations = {i['id']: i for i in ir['intents'] if i['risk'] == 'consequential'}
    assert set(mutations) == {'intent:'+name for name in expected}
    effects = {e['id']: e for e in ir['effects']}
    for intent in mutations.values():
        assert len(intent['effectRefs']) == 1
        effect = effects[intent['effectRefs'][0]['ref']]
        assert effect['risk'] == 'consequential'
        assert effect['owner'] == {'ref':intent['id']}
    assert next(i for i in ir['intents'] if i['id']=='intent:task-ai')['risk'] == 'external-read'
