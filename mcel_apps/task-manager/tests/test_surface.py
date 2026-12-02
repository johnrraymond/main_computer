from main_computer.mcel_semantic_other_apps_host import compile_semantic_app
from main_computer.mcel_semantic_generated_host import compile_p3_generated_candidate

def test_paired_surface_owns_canonical_identity():
    ir = compile_semantic_app('task-manager')
    assert ir['application']['appId'] == 'task-manager'
    assert not ir.get('layouts')
    assert ir['surfaces'][0]['interfaceIntent']['hierarchy']
    assert len(ir['intents']) == 19

def test_p3_experiment_is_independent_of_package():
    ir, composition = compile_p3_generated_candidate()
    assert ir['application']['appId'] == 'semantic-task-manager-generated-p3'
    assert not ir.get('layouts') and not ir['surfaces'][0].get('htmlBindings')
    assert composition['fingerprint']
