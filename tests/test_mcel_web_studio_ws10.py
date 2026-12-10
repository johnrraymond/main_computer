"""WS10 cutover: no old mount or API, exact bookmark migration, shared authority retained."""
from pathlib import Path
from urllib.parse import urlsplit
import ast
import json
import pytest
from main_computer.web_studio_retirement import replacement, retired_api, handle_retired_website_builder
from main_computer.mcel_applications_registry import read_registry
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate

ROOT = Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('prefix',['applications','apps','app'])
def test_bookmarks_preserve_exact_site(prefix):
    assert replacement(f'/{prefix}/website-builder') == '/applications/web-studio'
    assert replacement(f'/{prefix}/website-builder/hub-site?site=other&redirect=https://bad.example') == '/applications/web-studio?site=hub-site'
    assert replacement(f'/{prefix}/website-builder/johnrraymond/') == '/applications/web-studio?site=johnrraymond'

@pytest.mark.parametrize('path',['/applications/website-builder/../x','/applications/website-builder/%2e%2e','/applications/website-builder/a/b','/applications/website-builder/UPPER','/applications/website-builderish','/applications/web-studio?site=hub-site'])
def test_invalid_or_unrelated_route_not_migrated(path):
    assert replacement(path) is None

class Handler:
    def __init__(self,path): self.path=path; self.response=None; self.headers={}; self.json=None
    def send_response(self,status): self.response=status
    def send_header(self,k,v): self.headers[k]=v
    def end_headers(self): pass
    def _send_json(self,body,status=200): self.response=status; self.json=body

@pytest.mark.parametrize('method',['GET','POST'])
def test_legacy_api_closed_without_dispatch(method):
    for path in ('/api/applications/websites/sites','/api/applications/websites/site/save','/api/applications/websites/site/git','/api/applications/websites/site/publish','/api/applications/website-builder/chat/edit','/api/applications/website-builder/chat/apply-rag-proposal'):
        h=Handler(path+'?site=hub-site'); assert handle_retired_website_builder(h,method=method)
        assert h.response==410 and h.json['code']=='WEBSITE_BUILDER_RETIRED' and not h.headers
    for path in ('/api/applications/web-studio/projects','/api/sites/hub-site/blog/intent','/api/applications/deployment/controllers','/api/applications/email','/api/revision/website-scope'):
        h=Handler(path); assert not retired_api(path) and not handle_retired_website_builder(h,method=method)
        assert h.response is None

def test_redirect_is_get_only_and_not_cached():
    h=Handler('/applications/website-builder/hub-site?mcel-shell-child=1'); assert handle_retired_website_builder(h,method='GET')
    assert h.response==302 and h.headers=={'Location':'/applications/web-studio?site=hub-site','Cache-Control':'no-store','Content-Length':'0'}
    h=Handler('/applications/website-builder/hub-site'); assert not handle_retired_website_builder(h,method='POST')


def test_no_active_native_registration_or_mount():
    registry=read_registry(ROOT); entries=registry['apps']+registry['runtimeApps']; ids={a['id'] for a in entries}
    assert 'website-builder' not in ids and {'web-studio','email','slh','mcel-lab','revision-control'} <= ids
    for promoted in (False,True):
        html=render_applications_shell_candidate(ROOT,canonical_promoted=promoted)
        assert 'data-app="website-builder"' not in html and 'href="/applications/website-builder"' not in html
        assert 'data-app="mcel-lab"' in html
        if promoted: assert 'href="/applications/web-studio"' in html
    base=ROOT/'main_computer/web/applications'
    src=(base.parent/'applications.html').read_text(encoding='utf-8')
    assert 'website-builder' not in src
    # MCEL Lab independently needs the existing editor assets.
    assert 'https://unpkg.com/grapesjs' in src
    assert 'dom-bindings/websites.js' not in (base/'scripts/dom-bindings.js').read_text(encoding='utf-8')
    for name in ('scripts/app-routing.js','scripts/dom-bindings/navigation.js','scripts/desktop-icons.js'):
        assert 'website-builder' not in (base/name).read_text(encoding='utf-8')


def test_dispatch_retirement_precedes_legacy_or_canonical_mount():
    tree=ast.parse((ROOT/'main_computer/viewport_route_dispatch.py').read_text(encoding='utf-8'))
    for method in ('get','post'):
        f=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='dispatch_'+method)
        assert 'handle_retired_website_builder' in ast.unparse(f.body[0])
        assert 'handle_retired_website_builder' in ast.unparse(f.body[1])
        source=ast.unparse(f)
        assert 'self._handle_websites_site_' not in source and 'self._handle_website_builder_' not in source
        assert 'handle_web_studio_projects' in source


def test_retired_route_parser_has_no_duplicate_legacy_authority():
    tree = ast.parse((ROOT/'main_computer/viewport_state.py').read_text(encoding='utf-8'))
    names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert {'_application_route_parts', '_application_route_target'} <= names
    assert not {'_website_builder_route_site_id', '_is_website_builder_application_route'} & names
    assignments = {t.id for n in tree.body if isinstance(n, ast.Assign)
                   for t in n.targets if isinstance(t, ast.Name)}
    assert not {'APPLICATION_WEBSITE_BUILDER_ROUTE', 'APPLICATION_WEBSITE_BUILDER_SITE_RE'} & assignments
    # The admitted redirect parser still owns legacy bookmark compatibility.
    assert replacement('/applications/website-builder/hub-site') == '/applications/web-studio?site=hub-site'
