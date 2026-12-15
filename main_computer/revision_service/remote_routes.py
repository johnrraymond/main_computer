"""Narrow 02D route extension; invoked only inside the admitted 02C dispatcher."""
from main_computer.gitea_lifecycle import ExistingGitea
from main_computer.revision_remote import Gitea, RemoteError
from .service import RevisionError
from .selected import SelectedRevisions
from .remote_ops import RemoteOperations, INTENTS, translated


def dispatch_remote(service,method,parts,query,body):
    from main_computer.viewport_routes_revision_service import fields, query_fields, integer, ID
    with translated():
        from .live_fixture import dispatch_fixture
        fixture_result=dispatch_fixture(service,method,parts,query,body)
        if fixture_result is not None:return fixture_result
        from .group_routes import dispatch_groups
        group_result=dispatch_groups(service,method,parts,query,body)
        if group_result is not None:return group_result
        if parts==['remote-capabilities'] and method=='GET':
            query_fields(query)
            return 200,{'ok':True,'version':'0.5.0','tranche':'REVCTRL-02D','intents':list(INTENTS),'features':['gitea.health','gitea.lifecycle.read','remote.binding','remote.status','remote.repository','remote.inventory','publication.policy.retired','remotes.discovery','publication.preflight.github_origin','publication.push.github_origin','publication.preflight.local_gitea','publication.push.local_gitea','publication.push.all'],'production_writes':bool(service.production_paths),'production_target_requires_pinned_private_gitea':True,'trusted_checkout_github_origin_supported':True,'explicit_website_origin_supported':True,'trusted_checkout_local_gitea_public_supported':True,'mirroring_writes':False}
        if parts in (['gitea'],['gitea','lifecycle']) and method=='GET':
            query_fields(query)
            if parts==['gitea']:
                return 200,{'ok':True,**Gitea().health(),'compose_project':'main-computer-gitea','data_volume':'main-computer-applications_gitea-data'}
            if service.main_root is None: raise RevisionError('INSTALLATION_ROOT_REQUIRED','Existing service root unavailable.',503)
            v=ExistingGitea(service.main_root).git_server_status()
            return 200,{'ok':bool(v.get('ok')),'service':v['service'],'compose_project':v['compose_project'],'compose_file_exists':v['compose_file_exists'],'docker_available':v['docker_available'],'running':v['running'],'state':v['state']}
        if len(parts)==3 and parts[0]=='repositories' and ID.fullmatch(parts[1]):
            pid,kind=parts[1:]
            if kind in ('remotes','publication-preflight'):
                from .publication_preflight import discover, preflight
                query_fields(query)
                if kind=='remotes' and method=='GET':
                    return 200,{'ok':True,**discover(service,pid)}
                if kind=='publication-preflight' and method=='POST':
                    value=fields(body,('remote','expected_version','revision','branch','destination'))
                    return 200,{'ok':True,'preflight':preflight(service,pid,value)}
                raise RevisionError('METHOD_NOT_ALLOWED','Use GET for remote discovery or POST for publication preflight.',405)
            remote=RemoteOperations(SelectedRevisions(service))
            if method=='GET' and kind in ('remote-binding','publication-policy','remote-status','remote-repository','remote-inventory'):
                if kind=='remote-status':
                    q=query_fields(query,('branch',))
                    if not q.get('branch'):raise RevisionError('INVALID_QUERY','Explicit branch required.')
                elif kind=='remote-inventory':
                    q=query_fields(query,('kind','page'))
                    if not q.get('kind'):raise RevisionError('INVALID_QUERY','Inventory kind required.')
                    q['page']=integer(q.get('page','1'),1,1000)
                else:q=query_fields(query)
                return 200,{'ok':True,**remote.observe(pid,kind,q)}
            if method=='POST' and kind in ('remote-binding','publication-policy'):
                query_fields(query)
                if kind=='remote-binding':
                    value=fields(body,('target','expected_version','expected_binding_version'))
                    return 200,{'ok':True,'binding':remote.configure(pid,value,'binding')}
                value=fields(body,('expected_version','expected_policy_version','blocked_names','deny_patterns'))
                return 200,{'ok':True,'policy':remote.configure(pid,value,'policy')}
        if method=='POST' and parts==['intents'] and isinstance(body,dict) and body.get('kind') in INTENTS:
            query_fields(query);kind=body['kind'];required={'publish_revision':('branch','revision'),'publish_all':('branch','revision','destinations'),'publish_checkpoint':('tag','revision'),'fetch_remote_revision':('branch',),'provision_gitea_repository':(),'create_gitea_release':('tag','revision','title','draft')}[kind]
            if kind=='publish_revision' and ('remote' in body or 'destination' in body):
                required+=('remote','destination')
                if body.get('remote') not in ('origin','local-gitea'):raise RevisionError('UNSUPPORTED_TARGET','Expected origin or local-gitea.',422)
            value=fields(body,('kind','project_id','expected_version')+required)
            if not isinstance(value['project_id'],str) or not ID.fullmatch(value['project_id']):raise RevisionError('INVALID_INTENT','Invalid project ID.')
            from main_computer.revision_publication_diagnostics import trace_request, stage
            from contextlib import nullcontext
            with trace_request(service.state_root,value) if kind in ('publish_revision','publish_all') else nullcontext():
                with stage('api.publication_plan'):
                    plan=RemoteOperations(SelectedRevisions(service)).plan(value['project_id'],value['expected_version'],kind,{k:value[k] for k in required})
            return 201,{'ok':True,'plan':plan}
    return None
