"""WS09D8: read-only eligibility evidence for the two incumbent websites.
No adoption confirmation, publishing, service mutations or raw Compose export.
Run with the selected registered Mother controller; repeat for other placements.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import uuid
from urllib.parse import urlsplit
from unittest.mock import patch

from main_computer import web_studio_coolify as api, web_studio_publishing as pub
from main_computer import web_studio_remote_release as remote, website_project_manifest as w
from main_computer import website_mutation_authority as mutation
from main_computer.web_studio_runtime import record, cms_connection
from main_computer.website_coolify_harness import safe_status, _raw_items

SITES = ('hub-site', 'johnrraymond')
ROOT = Path(__file__).resolve().parents[1]
MAX_RESOURCES = 150
NAME = re.compile(r'[A-Za-z0-9_.-]{1,160}\Z')
IMAGE = re.compile(r'[A-Za-z0-9_./:@-]{1,200}\Z')


class ReadOnlyCoolify(api.Coolify):
    def request(self, method, path, body=None, **kwargs):
        if method != 'GET' or body is not None:
            raise RuntimeError('WS09D8_REMOTE_WRITE_REFUSED')
        return super().request(method, path, body, **kwargs)


def safe_name(value):
    return value if isinstance(value, str) and NAME.fullmatch(value) else None


def uid(value):
    return value if isinstance(value, str) and api.UUID.fullmatch(value) else None


def hosts(value):
    if not isinstance(value, str):
        return set()
    result = set()
    for part in value.split(','):
        try:
            u = urlsplit(part.strip())
            if u.scheme in ('http', 'https') and u.hostname and not u.username and not u.password:
                result.add(u.hostname.lower())
        except ValueError:
            continue
    return result


def local_info(root, site):
    p = w.load_website_project(root, site)
    legacy = record(record(p.manifest.get('publish_targets')).get('remote_prod'))
    current = record(p.manifest.get(api.KEY))
    domain = current.get('domain') or legacy.get('domain')
    hostname = urlsplit(pub._visit_url(domain)).hostname
    _, artifact = remote.capture(root, p)
    enabled = artifact['blog_enabled']
    cms = w._publish_directus_url_from_manifest(p.manifest)
    # A dormant CMS field is evidence, not a service to contact or silently remove.
    cms_host = next(iter(hosts(cms)), None)
    blockers = []
    if not enabled and cms:
        blockers.append('DORMANT_CMS_BINDING_REQUIRES_REVIEW')
    if enabled and not cms_host:
        blockers.append('ENABLED_BLOG_WITHOUT_EXTERNAL_CMS_BINDING')
    if w._directus_reset_required(cms_connection(p)) or cms_connection(p).get('mode') == 'overwrite_existing':
        blockers.append('DESTRUCTIVE_CMS_MODE_REFUSED')
    rows = pub._remote_receipts(root, site)
    if pub._unresolved(rows):
        blockers.append('UNRESOLVED_PUBLICATION_RECEIPT')
    if p.manifest.get(api.ADOPTION_KEY) or any(r.get('verified') and r.get('target',{}).get('mode') == 'coolify-api' for r in rows):
        blockers.append('ALREADY_MANAGED_OR_ADOPTED')
    return {'site': site, 'domain': 'https://' + hostname + '/', 'host': hostname,
            'legacy_route_scheme': urlsplit(pub._visit_url(domain)).scheme,
            'legacy_resource_ids': sorted({x for k in ('resource_uuid','service_uuid','application_uuid') if (x := uid(legacy.get(k)))}),
            'legacy_publish_mode': safe_name(legacy.get('publish_mode')),
            'configured_cms_host': cms_host, 'blog_enabled': enabled,
            'cms_url': 'https://' + cms_host if enabled and cms_host else '',
            'local_blockers': blockers, 'artifact': artifact,
            'revision': w._website_revision(p)}


def components(item):
    rows = []
    for kind in ('applications', 'databases'):
        raw = item.get(kind) or []
        if not isinstance(raw, list):
            raise ValueError('Invalid component inventory')
        for c in raw:
            if not isinstance(c, dict):
                raise ValueError('Invalid component inventory')
            rows.append((kind, c))
    return rows


def matches(item, kind, hostname, ids=()):
    entries = [item] + ([c for _, c in components(item)] if kind == 'service' else [])
    return any(hostname in hosts(x.get('fqdn')) or uid(x.get('uuid')) in ids for x in entries)


def compose_summary(item):
    spec = api.saved_spec(item)
    services = spec.get('services')
    if not isinstance(services, dict):
        raise ValueError('No services mapping')
    rows = []
    for name, s in services.items():
        if not isinstance(s, dict):
            raise ValueError('Invalid service declaration')
        env = s.get('environment', {})
        keys = list(env) if isinstance(env, dict) else [v.partition('=')[0] for v in env if isinstance(v,str)] if isinstance(env,list) else []
        mounts = s.get('volumes', [])
        rows.append({'name': safe_name(name), 'image': s.get('image') if isinstance(s.get('image'),str) and IMAGE.fullmatch(s['image']) else None,
                     'fields': sorted(x for k in s if (x:=safe_name(k))),
                     'environment_keys': sorted(x for k in keys if (x:=safe_name(k))),
                     'mount_count': len(mounts) if isinstance(mounts,list) else None,
                     'has_ports': bool(s.get('ports')), 'has_networks': bool(s.get('networks')),
                     'cms_host': next(iter(hosts(env.get('DIRECTUS_URL'))),None) if isinstance(env,dict) else None})
    return {'digest': api.sha(spec), 'top_level_fields': sorted(x for k in spec if (x:=safe_name(k))), 'services':rows,
            'declared_volume_count': len(spec.get('volumes') or {}), 'declared_network_count':len(spec.get('networks') or {})}


def placement_index(client):
    inv = api.inventory(client)
    by_resource = {}; by_environment = {}
    for server in inv['servers']:
        sid = server['uuid']
        rows = _raw_items(client.request('GET','/servers/'+sid+'/resources'),'resources')
        for row in rows:
            if rid := uid(row.get('uuid')):
                by_resource.setdefault(rid,set()).add(sid)
    for project in inv['projects']:
        pid = project['uuid']
        for env in api.environments(client,pid,inv['projects']):
            eid = env['uuid']; detail = client.request('GET','/projects/'+pid+'/'+eid)
            if detail.get('uuid') != eid or type(detail.get('id')) is not int:
                raise ValueError('Environment identity unavailable')
            by_environment.setdefault(detail['id'],[]).append((pid,eid))
    return by_resource, by_environment


def inventory(client):
    # Service list entries may omit component routes. Read detail for each
    # bounded service; inspect application-type resources separately.
    out=[]; errors=[]
    for kind, endpoint in (('service','/services'),('application','/applications')):
        try:
            rows = _raw_items(client.request('GET',endpoint), endpoint[1:])
            if len(rows)>MAX_RESOURCES:
                raise ValueError('Resource inventory exceeds bound')
        except Exception as exc:
            errors.append({'endpoint':endpoint,'error_type':type(exc).__name__});continue
        for row in rows:
            rid=uid(row.get('uuid'))
            if not rid:
                errors.append({'endpoint':endpoint,'error_type':'InvalidResourceUUID'});continue
            try:
                detail=client.request('GET',endpoint+'/'+rid)
                if not isinstance(detail,dict) or detail.get('uuid')!=rid:
                    raise ValueError('Resource identity changed')
                out.append((kind,detail))
            except Exception as exc:
                errors.append({'endpoint':endpoint,'uuid':rid,'error_type':type(exc).__name__})
    return out,errors


# Only fixed, source-defined canonical rejection messages may enter the report.
# Never serialize exceptions, raw controller replies, raw declarations or tokens.
REVIEW_ERRORS = {
    'Unexpected component inventory; no adoption', 'Coolify public route changed',
    'Adoption requires standalone web service without persistent storage',
    'Existing web declaration requires separate migration review',
    'Existing credential or service configuration requires review',
    'Existing CMS binding differs; no adoption','Existing site identity differs',
    'Unsupported existing CMS provider','Existing website must be running for adoption review',
    'Existing CMS binding differs','Existing website domain differs','Recorded legacy resource differs',
    'Existing managed or unresolved publication; adoption refused','Legacy managed release history requires separate migration review',
    'Existing configured target differs','Website domain already assigned to another local project',
    'Resource already assigned to another local project','Resource already has another local publication history',
    'Website DNS does not match selected server','CMS binding requires enabled Blog',
    'Bind an existing HTTPS Directus service or explicitly select managed CMS before publishing Blog',
    'Destructive CMS reset is not admitted','Already managed or unnamed resource; adoption refused',
    'Remote HTTPS verification did not return 200','Existing adoption is immutable; review required',
    'Saved Compose evidence unavailable; review required','Coolify placement or registered API authority unavailable',
    'Inline Coolify artifact budget exceeded; no alternate transport',
}


def refuse_recovery(*args, **kwargs):
    raise RuntimeError('WS09D8_PENDING_SOURCE_TRANSACTION_REFUSED')


def review_site(root, local, rows, errors, placements, network, controller):
    servers, envs = placements
    matching=[(k,r) for k,r in rows if matches(r,k,local['host'],local['legacy_resource_ids'])]
    cms_matches=[{'kind':k,'uuid':uid(r.get('uuid'))} for k,r in rows
                 if local['blog_enabled'] and local['configured_cms_host'] and matches(r,k,local['configured_cms_host'])]
    result={'local':local,'cms_resource_matches':cms_matches,'candidates':[], 'status':'BLOCKED'}
    for kind,item in matching:
        rid=uid(item['uuid'])
        row={'kind':kind,'uuid':rid,'status':safe_status(item.get('status')),
             'route_match':matches(item,kind,local['host']), 'legacy_id_match':rid in local['legacy_resource_ids'],
             'components':[{'kind':k,'uuid':uid(c.get('uuid')),'name':safe_name(c.get('name')),
                            'status':safe_status(c.get('status')),'website_route':local['host'] in hosts(c.get('fqdn'))}
                           for k,c in components(item)] if kind=='service' else []}
        result['candidates'].append(row)
        if kind=='service':
            try:row['compose']=compose_summary(item)
            except Exception as exc:row['compose_error_type']=type(exc).__name__
        sid=sorted(servers.get(rid,set()))
        env=envs.get(item.get('environment_id'),[])
        row['server_candidates']=sid
        row['environment_candidates']=[{'project_uuid':p,'environment_uuid':e} for p,e in env]
        if len(sid)==len(env)==1:
            row['config']={'network':network,'controller_id':controller,'server_uuid':sid[0],
                           'project_uuid':env[0][0],'environment_uuid':env[0][1],
                           'domain':local['domain'],'cms_url':local['cms_url']}
    if errors:
        result['reason']='INCOMPLETE_CONTROLLER_INVENTORY';return result
    if len(matching)!=1:
        result['reason']='NO_MATCH_IN_SELECTED_CONTROLLER' if not matching else 'AMBIGUOUS_RESOURCE';return result
    candidate=result['candidates'][0]
    if candidate['kind']!='service' or not candidate['route_match'] or 'config' not in candidate:
        result['reason']='EXISTING_RESOURCE_TYPE_ROUTE_OR_PLACEMENT_REQUIRES_REVIEW';return result
    if local['local_blockers']:
        result['reason']='LOCAL_ADOPTION_BLOCKER';return result
    try:
        with patch.object(mutation,'recover',refuse_recovery):
            snapshot=pub._adoption_review(root,w.load_website_project(root,local['site']),candidate['config'],candidate['uuid'])
        result.update(status='ELIGIBLE_FOR_EXPLICIT_REVIEW',snapshot=snapshot)
    except Exception as exc:
        result['reason']='CANONICAL_ADOPTION_REFUSED';result['error_type']=type(exc).__name__
        if str(exc) in REVIEW_ERRORS:result['canonical_reason']=str(exc)
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--network',default=os.getenv('MCEL_WS09D3_NETWORK'))
    parser.add_argument('--controller',default=os.getenv('MCEL_WS09D3_CONTROLLER_ID'))
    parser.add_argument('--offline',action='store_true')
    args=parser.parse_args(argv)
    if not args.offline and (args.network not in ('mainnet','testnet','test','dev') or not isinstance(args.controller,str) or not re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,119}',args.controller)):
        parser.error('Select a registered --network and --controller (or retain WS09D3 environment variables).')
    root=ROOT; run=uuid.uuid4().hex[:16]
    folder=root/'runtime/reports/web-studio/WS09D8'/run;folder.mkdir(parents=True,exist_ok=False)
    path=folder/'report.json'
    report={'schema':'web-studio.ws09d8.review.v1','run_id':run,'read_only':True,'status':'INCOMPLETE',
            'scope':{'network':args.network,'controller':args.controller,'offline':args.offline},'sites':[]}
    def journal():mutation.atomic_bytes(path,(json.dumps(report,indent=2)+'\n').encode())
    journal();print('WS09D8 REPORT',path,flush=True)
    try:
        locals_=[local_info(root,s) for s in SITES]
        if args.offline:
            report.update(status='OFFLINE_ONLY',sites=[{'local':s,'status':'NOT_LIVE_REVIEWED'} for s in locals_]);return 0
        with patch.object(api,'Coolify',ReadOnlyCoolify):
            url,token,_,_,_=api.registered_controller(root/'runtime/state',args.network,args.controller,'ws09d8-'+run)
            client=ReadOnlyCoolify(url,token,registered_controller=True)
            print('WS09D8 inventory selected registered controller',flush=True)
            rows,errors=inventory(client);report['inventory_errors']=errors;journal()
            placements=placement_index(client)
            for local in locals_:
                row=review_site(root,local,rows,errors,placements,args.network,args.controller)
                report['sites'].append(row);journal()
                print('WS09D8',local['site'],row['status'],row.get('reason',''),flush=True)
        report['status']='REVIEW_COMPLETE' if not errors else 'INCOMPLETE_CONTROLLER_INVENTORY'
        return 0 if not errors else 2
    except Exception as exc:
        report.update(status='REVIEW_INCOMPLETE',error_type=type(exc).__name__);return 2
    finally:
        journal();print('WS09D8',report['status'],path,flush=True)


if __name__=='__main__':
    raise SystemExit(main())
