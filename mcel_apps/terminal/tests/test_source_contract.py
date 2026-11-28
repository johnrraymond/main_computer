from main_computer.mcel_terminal_application import compile_terminal_application


def test_terminal_is_a_composed_surface():
    ir = compile_terminal_application()
    nodes = ir['surfaces'][0]['nodes']
    surface = next(n for n in nodes if n['nodeKind'] == 'terminal-surface')
    navigation = next(n for n in nodes if n['nodeKind'] == 'terminal-navigation')
    assert surface['elementId'] == 'element.compute.terminal'
    assert navigation['terminal']['ref'] == surface['id']
