import re
from main_computer.mcel_slh_application import ROUTES, render_slh_page
from main_computer.mcel_slh_target_navigation import MANAGEMENT_ROUTES


def test_native_deep_links_are_in_generated_host():
    for route, view in ROUTES.items():
        page = render_slh_page(view)
        target = "remote-seh" if view == "remote-seh" else "network" if view.startswith("network") else "local"
        assert f'data-mcel-slh-target="{target}"' in page, route
        for name, href in MANAGEMENT_ROUTES.items():
            assert re.search(r'<a role="tab" href="' + re.escape(href) + r'" data-slh-target="' + name + r'"', page)
        assert f'data-slh-target="{target}" aria-selected="true"' in page
        assert 'id="mcel-workbench"' in page
        assert f'data-mcel-slh-initial-view="{"worker-bank" if view.endswith("worker-bank") else "overview"}"' in page
