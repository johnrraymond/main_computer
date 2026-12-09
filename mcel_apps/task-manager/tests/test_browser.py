from main_computer.mcel_semantic_other_apps_host import render_semantic_page


def test_deployed_task_manager_mounts_through_the_semantic_workbench():
    html = render_semantic_page("task-manager", promoted=True)
    assert 'id="mcel-workbench"' in html
    assert 'window.__mcelWorkbench=Object.freeze' in html
    assert 'Semantic application ready' in html
    assert 'id="task-manager-app"' not in html
