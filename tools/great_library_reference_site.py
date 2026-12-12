"""Create an ordinary Web Studio reference website; never publish implicitly."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from main_computer import website_project_manifest as w
from main_computer import web_studio_runtime as runtime
from main_computer.website_mutation_authority import authority

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'tools/fixtures/glr07f'


def reference_files():
    return {key:(SOURCE / name).read_text(encoding='utf-8') for key,name in
            [('html','index.html'),('css','style.css'),('js','script.js')]}


def create_reference(root, site):
    root = Path(root).resolve()
    if w.validate_site_id(site) != site or not site.startswith(('open-shelf','glr07f-')):
        raise ValueError('Use an exact new open-shelf or glr07f- site ID')
    with authority(root):
        if w.safe_site_dir(root,site).exists() or site in w.archived_website_ids(root):
            raise ValueError('Reference site already exists or is archived; no overwrite')
        config = json.dumps({'runtimes':[{'runtime':'great-library'}]})
        runtime.validate_config(config)
        from main_computer.web_studio_glr_provision import package
        package(root)  # Refuse missing or incompatible package before creating a project.
        sources = reference_files()
        # Same project creation and runtime mutation authorities as the Web Studio route.
        w.create_local_platform_website_project(root,site,'Open Shelf')
        revision = w.read_website_project_files(root,site)['revision']
        runtime.mutation(root,site,{'site_id':site,'revision':revision,'operation':'configure-backend','confirm':True,'config':config})
        revision = w.read_website_project_files(root,site)['revision']
        w.save_website_project_files(root,site,expected_revision=revision,**sources)
        info = runtime.inspect_runtime(root,site)
        if info['config'] != json.loads(config) or info['packaged_runtime_contracts']['great-library']['status'] != 'described_not_provisioned':
            raise ValueError('Reference saved but runtime contract unavailable; inspect in Web Studio')
        return {'site_id':site,'revision':w.read_website_project_files(root,site)['revision'],
                'runtime':'great-library','deployed':False,'workspace':'/applications/web-studio?site='+site}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site',default='open-shelf')
    parser.add_argument('--write',action='store_true',help='Explicitly create a new saved website (no deploy)')
    args=parser.parse_args(argv)
    if not args.write:
        parser.error('--write is required to create the reference website')
    print(json.dumps(create_reference(ROOT,args.site),indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
