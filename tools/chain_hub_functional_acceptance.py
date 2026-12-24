"""FA01: reuse Mother, Hub Control, public smoke and isolated QBFT tests.

No deployed mutation, paid work, or model inference. The quorum lane creates
only uniquely named local Docker resources. Reports are functional evidence,
not a release artifact signature.
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BASE = Path('runtime/reports/chain-hub-functional-acceptance')
SCHEMA = 'main-computer.fa01.v1'
NETWORKS = {'mainnet': 42424240, 'testnet': 42424241}
ISOLATION_TESTS = (
    'tests/test_stable_hub_worker_live_session.py::test_worker_live_session_uses_open_websocket_and_fdb_style_owner_directory',
    'tests/test_stable_hub_crash_recovery.py::test_fresh_heartbeat_prevents_lease_recovery',
    'tests/test_stable_hub_crash_recovery.py::test_expired_connection_without_acceptance_is_retired_without_credit_mutation',
    'tests/test_stable_hub_worker_market.py::test_market_directory_excludes_closed_over_budget_missing_capability_and_full_workers',
    'tests/test_stable_hub_multisession_keys.py::test_stable_hub_rejects_wrong_chain_signed_msk_request',
    'tests/test_fa01_network_isolation.py::test_foreign_wallet_authorization_and_credits_are_isolated',
)


def require(value, reason):
    if not value:
        raise ValueError(reason)


def hash32(value):
    require(isinstance(value, str) and re.fullmatch(r'0x[0-9a-fA-F]{64}', value), 'INVALID_BLOCK_HASH')
    return value.lower()


def block(rpc, tag):
    row = rpc('eth_getBlockByNumber', [tag, False])
    require(isinstance(row, dict), 'BLOCK_UNAVAILABLE')
    n = int(row['number'], 16)
    if tag.startswith('0x'):
        require(n == int(tag, 16), 'BLOCK_HEIGHT_MISMATCH')
    return n, hash32(row['hash'])


def verify_genesis(rpcs, genesis, chain_id):
    """Independent authorized validator routes, plus Mother genesis artifact.

    A chain ID alone is insufficient (local Test and public Testnet share one).
    This is a live genesis identity comparison, not a local state-trie rebuild.
    """
    require(len(rpcs) >= 2 and 'public' in rpcs, 'INDEPENDENT_CONTROLLER_RPC_REQUIRED')
    require(int(genesis['config']['chainId']) == chain_id, 'MOTHER_GENESIS_CHAIN_MISMATCH')
    hashes = {}
    for name, rpc in rpcs.items():
        require(int(rpc('eth_chainId', []), 16) == chain_id, 'RPC_CHAIN_MISMATCH')
        header = rpc('eth_getBlockByNumber', ['0x0', False])
        require(int(header['number'], 16) == 0, 'GENESIS_HEIGHT_MISMATCH')
        hashes[name] = hash32(header['hash'])
        # These are the immutable, explicitly configured header fields, not
        # SHA256 of JSON compared incorrectly to an Ethereum block hash.
        for field in ('timestamp', 'gasLimit', 'difficulty', 'nonce'):
            if field in genesis:
                require(int(str(header[field]), 16) == int(str(genesis[field]), 16), 'GENESIS_HEADER_MISMATCH:' + field)
        for field in ('extraData', 'mixHash'):
            if field in genesis:
                require(header[field].lower() == genesis[field].lower(), 'GENESIS_HEADER_MISMATCH:' + field)
        if 'coinbase' in genesis:
            require(header['miner'].lower() == genesis['coinbase'].lower(), 'GENESIS_HEADER_MISMATCH:miner')
        if 'baseFeePerGas' in genesis:
            require(int(header['baseFeePerGas'],16) == int(genesis['baseFeePerGas'],16), 'GENESIS_HEADER_MISMATCH:baseFeePerGas')
    require(len(set(hashes.values())) == 1, 'GENESIS_HASH_DISAGREEMENT')
    return hashes


def runtime_equivalence(rpcs, genesis, contracts):
    alloc = {str(k).lower().removeprefix('0x'): v for k, v in genesis['alloc'].items()}
    proof = {}
    for name, row in contracts.items():
        address = row['address'].lower()
        entry = alloc.get(address.removeprefix('0x'))
        expected = entry.get('code') if isinstance(entry, dict) else None
        require(isinstance(expected, str) and re.fullmatch(r'0x(?:[0-9a-fA-F]{2})+', expected), 'GENESIS_RUNTIME_ARTIFACT_MISSING:' + name)
        expected = expected.lower()
        # The digest-bound genesis artifact is the expected bytecode. A live
        # node need not retain historical block-zero state to prove its current
        # deployed runtime matches that artifact.
        for route, rpc in rpcs.items():
            code = rpc('eth_getCode', [address, 'latest'])
            require(isinstance(code, str) and re.fullmatch(r'0x(?:[0-9a-fA-F]{2})+', code), 'DEPLOYED_RUNTIME_UNAVAILABLE:' + name + ':' + route)
            require(code.lower() == expected, 'DEPLOYED_RUNTIME_MISMATCH:' + name + ':' + route)
        proof[name] = {'address': address, 'code_sha256': hashlib.sha256(bytes.fromhex(expected[2:])).hexdigest()}
    require(bool(proof), 'NO_CONTRACT_ARTIFACTS')
    return proof


def finality(rpcs, validators, timeout=60):
    """QBFT committed blocks have immediate finality. Verify a common block
    at an advancing height across the public and all authoritative routes."""
    expected = {v.lower() for v in validators}
    require(bool(expected), 'EMPTY_VALIDATOR_SET')
    first = min(block(rpc, 'latest')[0] for rpc in rpcs.values())
    start_hashes = {block(rpc, hex(first))[1] for rpc in rpcs.values()}
    require(len(start_hashes) == 1, 'INITIAL_COMMITTED_BLOCK_DISAGREEMENT')
    end = time.monotonic() + timeout
    while True:
        second = min(block(rpc, 'latest')[0] for rpc in rpcs.values())
        if second > first:
            break
        require(time.monotonic() < end, 'NO_COMMITTED_BLOCK_ADVANCE')
            # No mutation or transaction needed to advance QBFT.
        time.sleep(2)
    hashes = {block(rpc, hex(second))[1] for rpc in rpcs.values()}
    require(len(hashes) == 1, 'COMMITTED_BLOCK_DISAGREEMENT')
    for rpc in rpcs.values():
        require({v.lower() for v in rpc('qbft_getValidatorsByBlockNumber', [hex(second)])} == expected, 'COMMITTED_VALIDATOR_SET_MISMATCH')
    return {'first': first, 'second': second, 'first_hash': next(iter(start_hashes)), 'second_hash': next(iter(hashes)), 'validator_count': len(expected), 'routes': sorted(rpcs)}


def live_network(network, mother_state_root=None):
    from scripts import smoke_hub_network_client as smoke
    from tools import mother_preflight_paranoia_validator_set as mother
    from tools.mother.common.deployment_node_add_replica_sync_v2 import _discover_genesis
    from main_computer.hub_networks import load_hub_network_registry
    profile = load_hub_network_registry().get(network)
    require(profile.chain_id == NETWORKS[network] and profile.kind == network, 'CANONICAL_NETWORK_PROFILE_MISMATCH')
    require(not os.environ.get(smoke.ROUTES_ENV, '').strip() and os.environ.get(smoke.REQUIRE_ENV, '').strip().lower() not in ('1','true','yes'), 'PUBLIC_RPC_PRIVATE_ROUTE_CONFIGURED')
    result = smoke.run_public_preflight(profile, hub_url=profile.hub_url, deployment_manifest=None, repo_root=ROOT, timeout=20)
    require(result['ok'] is True, 'PUBLIC_NETWORK_SMOKE_FAILED:' + ','.join(k for k,v in result['checks'].items() if not v))
    state_root = Path(mother_state_root) if mother_state_root else ROOT / 'runtime/state'
    args = mother.build_parser().parse_args(
        ['--network', network, '--runtime-state-root', str(state_root)])
    observed = mother.run(args)
    require(observed['status'] == 'pass' and observed['validator_set_matches'] is True and observed['summary']['live_mutation_performed'] is False, 'MOTHER_VALIDATOR_TOPOLOGY_NOT_VERIFIED')
    require(observed['public_rpc_url'] == profile.chain_rpc_url and observed['chain_id'] == profile.chain_id, 'MOTHER_PUBLIC_RPC_MISMATCH')
    path = Path(observed['topology_evidence']['path'])
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == observed['topology_evidence']['sha256'], 'TOPOLOGY_EVIDENCE_CHANGED')
    topology = mother._topology_body(json.loads(raw))
    # Use Mother’s existing digest-bound genesis discovery, never an RPC
    # snapshot saved as its own expected genesis.
    paths = mother.MotherPaths(runtime_state_root=state_root).resolve_private_state_paths()
    private = mother.read_private_state(paths, operation=mother._operation(network))
    try:
        genesis, source = _discover_genesis(paths, private, network=network, genesis_sha256=topology['genesis_sha256'])
    except Exception:
        print('FA01 chain-'+network, 'GENESIS_DIAGNOSTICS', json.dumps({
            'genesis_sha256': topology.get('genesis_sha256'),
            'mother_root_name': paths.root.name,
            'search_roots': {n: (paths.root / n).exists() for n in ('actions', 'evidence', 'harness-runs')},
            'evidence_path_name': path.name,
        }, sort_keys=True), flush=True)
        raise
    controllers = {topology['services'][node]['controller_id'] for node in topology['nodes']}
    require(bool(controllers), 'VALIDATOR_CONTROLLER_SET_MISSING')
    candidates = mother._controller_local_rpc_candidates(private, network=network, route_url=profile.chain_rpc_url)
    rpcs = {'public': lambda method, params: smoke.rpc_json(profile.chain_rpc_url, method, params, timeout=20)}
    for c in candidates:
        if c['controller_id'] in controllers:
            rpcs[c['controller_id']] = lambda method, params, c=c: mother._rpc(c['url'], method, params, timeout=20, max_response_bytes=4*1024*1024, host_header=c['host_header'])
    require(set(rpcs)-{'public'} == controllers, 'VALIDATOR_CONTROLLER_RPC_COVERAGE_INCOMPLETE')
    hashes = verify_genesis(rpcs, genesis, profile.chain_id)
    out = {'network': network, 'chain_id': profile.chain_id, 'public_smoke_checks': result['checks'], 'genesis_hashes': hashes, 'genesis_artifact_sha256': source['sha256'], 'topology_sha256': observed['topology_evidence']['sha256'], 'controllers': sorted(controllers), 'validator_set': sorted(observed['live_validator_set']), 'mother_topology_verified': True}
    # Record these independently so a later runtime-code mismatch doesn't
    # discard the already verified public genesis/network evidence.
    for name, action in [('finality', lambda: finality(rpcs, observed['live_validator_set'])), ('runtime_equivalence', lambda: runtime_equivalence(rpcs, genesis, smoke.public_contract_records(profile)))]:
        try:
            out[name] = action()
        except Exception as exc:
            out[name+'_error'] = safe_error(exc)
            # No exception message or local values from third-party code.
            out[name+'_error_location'] = error_location(exc)
    return out


def live_hubs(network, mother_state_root=None):
    from tools.hub_topology_check import observe_topology
    from tools.hub_control.common.models import HubContext
    from tools.hub_control.common.deployment import observe_hub
    from scripts import smoke_hub_network_client as smoke
    from main_computer.hub_networks import load_hub_network_registry
    from main_computer.stable_hub import stable_hub_contract
    profile = load_hub_network_registry().get(network)
    observed = {}
    diagnostics = {}
    def observer(target, **kwargs):
        require(target['hub_runtime'] == 'stable', 'INCOMPATIBLE_HUB_RUNTIME')
        result = observe_hub(target, wait_timeout_s=60)
        diagnostics[target['hub_id']] = {'verified': result.get('verified') is True, 'reason': safe_token(result.get('reason')), 'failed_checks': sorted(k for k,v in result.get('checks', {}).items() if v is not True)}
        if result.get('verified') is True:
            diagnostics[target['hub_id']]['stage'] = 'runtime_attested'
            identity = result['identity']; topo = result['topology']; health = result['health']
            require(identity['contract'] == topo['contract'] == stable_hub_contract(), 'HUB_PROTOCOL_CONTRACT_MISMATCH')
            require(topo['topology']['kind'] == 'main_computer.stable_hub_topology.v1', 'HUB_TOPOLOGY_VERSION_MISMATCH')
            require(identity['network']['network_key'] == network and identity['network']['network_kind'] == network and int(identity['network']['chain_id']) == profile.chain_id, 'HUB_NETWORK_MISMATCH')
            require(identity['hub_id'] == topo['hub_id'] == health['hub_id'] == target['hub_id'], 'CONCRETE_HUB_IDENTITY_MISMATCH')
            require(identity['cluster_id'] == topo['topology']['cluster_id'] == health['cluster_id'], 'HUB_CLUSTER_MISMATCH')
            diagnostics[target['hub_id']]['stage'] = 'identity_verified'
            observed[target['hub_id']] = {'members': sorted(h['hub_id'] for h in topo['topology']['hubs']), 'cluster': identity['cluster_id'], 'version': topo['topology']['kind'], 'checks': result['checks'], 'public_url': target['public_url']}
        return result
    context = HubContext.from_repo(ROOT)
    if mother_state_root:
        # Bound operator state: whole context derives from operator repo
        # (state root is <repo>/runtime/state), not candidate-local roots.
        operator_root = Path(mother_state_root).resolve().parents[1]
        context = HubContext.from_repo(operator_root)
    result = observe_topology(context, network, hub_observer=observer)
    if not (result['status'] == 'PASS' and result['errors'] == [] and result['accepted_projection']['status'] == 'current'):
        detail = {'status': safe_token(result['status']), 'error_codes': [safe_token(e.get('code')) for e in result['errors']], 'reason_codes': sorted({code for e in result['errors'] for code in re.findall(r'\b(?:HUB|INCOMPATIBLE_HUB|CONCRETE_HUB)_[A-Z0-9_]+\b', str(e.get('message', '')))}), 'projection': safe_token(result.get('accepted_projection', {}).get('status')), 'observations': diagnostics, 'missing_hubs': result.get('missing_hubs', []), 'extra_hubs': result.get('extra_hubs', []), 'admin_location_drift': result.get('admin_location_drift', [])}
        print('FA01 hubs-'+network, 'TOPOLOGY_DIAGNOSTICS', json.dumps(detail, sort_keys=True), flush=True)
        return {'network': network, 'chain_id': profile.chain_id, 'mother_coolify_agree': False, 'topology_diagnostics': detail, 'topology_error': 'HUB_TOPOLOGY_NOT_VERIFIED'}
    ids = sorted(result['state_hubs_active'])
    require(ids and sorted(observed) == ids and all(row['members'] == ids for row in observed.values()), 'HUB_MEMBERSHIP_MISMATCH')
    entry = smoke.verify_stable_hub(profile, hub_url=profile.hub_url, timeout=20)
    require(sorted(entry['advertised_hub_ids']) == ids and all(row['cluster'] == entry['cluster_id'] for row in observed.values()), 'HUB_ENTRY_MEMBERSHIP_MISMATCH')
    return {'network': network, 'chain_id': profile.chain_id, 'members': ids, 'hubs': observed, 'mother_coolify_agree': True, 'entry_verified': True}


def error_location(exc):
    frames = traceback.extract_tb(exc.__traceback__)
    return [f'{Path(frame.filename).name}:{frame.name}:{frame.lineno}' for frame in frames[-3:]]


def safe_token(value):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_:-]{1,160}', value) else 'UNAVAILABLE'


def safe_error(exc):
    # Only emit locally authored assertion codes. Third-party exceptions may
    # contain secrets, URLs or administrative configuration.
    msg = str(exc)
    return msg if isinstance(exc, ValueError) and re.fullmatch(r'[A-Z][A-Za-z0-9_:-]{0,200}', msg) else type(exc).__name__


def local_docker():
    require(shutil.which('docker') is not None, 'LOCAL_DOCKER_CLI_UNAVAILABLE')
    require(not os.environ.get('DOCKER_HOST') and not os.environ.get('DOCKER_CONTEXT'), 'EXPLICIT_DOCKER_ENDPOINT_NOT_ALLOWED')
    result = subprocess.run(['docker','context','inspect','--format','{{.Endpoints.docker.Host}}'], capture_output=True, text=True, check=True, timeout=15)
    require(result.stdout.strip().startswith(('npipe://','unix://')), 'LOCAL_DOCKER_REQUIRED')


def advancing(height, previous, timeout=600):
    # Validators run in background Docker containers; under machine load
    # block production can lag minutes. Wait long, report progress, only
    # then call it a timeout.
    started = time.monotonic()
    end = started + timeout
    last_report = 0
    while True:
        n = height()
        if n > previous:
            return n
        elapsed = time.monotonic() - started
        require(time.monotonic() < end, 'QUORUM_BLOCK_ADVANCE_TIMEOUT')
        if elapsed - last_report >= 30:
            last_report = elapsed
            print(f'FA01 quorum waiting block advance height={n} previous={previous} elapsed={elapsed:.0f}s timeout={timeout}s', flush=True)
        time.sleep(2)


def select_docker_subnet(networks):
    occupied = [ipaddress.ip_network(entry['Subnet'], strict=False)
                for network in networks for entry in (network.get('IPAM', {}).get('Config') or [])
                if entry.get('Subnet')]
    # Preserve the original choice when free. Compare whole CIDR ranges,
    # including larger pools, not just equality of subnet strings.
    for octet in [243, *[n for n in range(240, 256) if n != 243], *range(240)]:
        candidate = ipaddress.ip_network(f'172.29.{octet}.0/24')
        if not any(n.version == 4 and candidate.overlaps(n) for n in occupied):
            return str(candidate)
    for second in range(16, 32):
        if second == 29:
            continue
        for third in range(256):
            candidate = ipaddress.ip_network(f'172.{second}.{third}.0/24')
            if not any(n.version == 4 and candidate.overlaps(n) for n in occupied):
                return str(candidate)
    raise ValueError('NO_FREE_QUORUM_DOCKER_SUBNET')


def available_docker_subnet():
    ids = subprocess.run(['docker','network','ls','-q'], capture_output=True, text=True, check=True, timeout=30).stdout.split()
    require(bool(ids), 'DOCKER_NETWORK_INVENTORY_UNAVAILABLE')
    networks = json.loads(subprocess.run(['docker','network','inspect',*ids], capture_output=True, text=True, check=True, timeout=30).stdout)
    require(isinstance(networks, list) and len(networks) == len(ids), 'DOCKER_NETWORK_INVENTORY_INCOMPLETE')
    return select_docker_subnet(networks)


def quorum():
    from tools import smoke_besu_qbft_one_validator as lab
    local_docker()
    subnet = available_docker_subnet()
    print('FA01 quorum DOCKER_SUBNET', subnet, flush=True)
    token = uuid.uuid4().hex[:12]
    prefix = 'fa01-qbft-'+token
    # Existing lab's destructive cleanup is confined to these unique names.
    saved = (lab.GENESIS_CONTAINER, lab.VALIDATOR_CONTAINER_PREFIX, lab.RPC_NODE_CONTAINER, lab.DOCKER_NETWORK)
    lab.GENESIS_CONTAINER, lab.VALIDATOR_CONTAINER_PREFIX, lab.RPC_NODE_CONTAINER, lab.DOCKER_NETWORK = (prefix+'-genesis', prefix+'-validator', prefix+'-rpc', prefix+'-network')
    runtime = ROOT/'runtime/state/fa01'; runtime.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix=prefix+'-', dir=runtime) as tmp:
            args = lab.parse_args(['up','--runtime-dir',tmp,'--chain-id','42424999','--port-base','33000','--public-rpc-port','33010','--docker-subnet',subnet,'--image',lab.DEFAULT_IMAGE])
            names = lab.all_smoke_containers(); net = lab.DOCKER_NETWORK
            # Refuse any name collision, even though randomized names should
            # not collide. Do not clean resources which we did not create.
            def absent():
                containers = subprocess.run(['docker','ps','-a','--format','{{.Names}}'],capture_output=True,text=True,check=True,timeout=30).stdout.splitlines()
                networks = subprocess.run(['docker','network','ls','--format','{{.Name}}'],capture_output=True,text=True,check=True,timeout=30).stdout.splitlines()
                return not set(names).intersection(containers) and net not in networks
            require(absent(), 'QUORUM_LAB_RESOURCE_COLLISION')
            try:
                require(lab.start_lab(args, cleanup_on_failure=True) == 0, 'QUORUM_LAB_START_FAILED')
                urls = lab.rpc_urls_for_ports(lab.resolve_rpc_ports(args)); url = urls[0]
                def height(): return int(lab.rpc_call(url,'eth_blockNumber'),16)
                initial = height(); advancing(height,initial)
                lab.run(['docker','stop',lab.validator_container(4)])
                one_down = height(); one_advance = advancing(height,one_down)
                lab.run(['docker','stop',lab.validator_container(3)])
                time.sleep(10) # let an already committed block arrive
                halt_start = height(); time.sleep(20); halt_end = height()
                require(halt_start == halt_end, 'QBFT_ADVANCED_WITHOUT_QUORUM')
                lab.run(['docker','start',lab.validator_container(3)])
                resumed = advancing(height,halt_end)
                lab.run(['docker','start',lab.validator_container(4)])
                expected = [v['address'] for v in lab.metadata_validators(Path(tmp))]
                for u in urls: lab.wait_for_rpc(u,timeout_seconds=120)
                lab.verify_chain_ids(urls,expected_chain_id=42424999)
                for u in urls: lab.verify_validator_set(u,expected_addresses=expected)
                rpcs = {str(i):lambda method,params,u=u:lab.rpc_call(u,method,params) for i,u in enumerate(urls)}
                common = finality(rpcs,expected,timeout=120)
                proof = {'chain_id':42424999,'validator_count':4,'one_down_before':one_down,'one_down_after':one_advance,'two_down_before':halt_start,'two_down_after':halt_end,'recovered_height':resumed,'all_four_finality':common}
            finally:
                lab.stop_smoke_containers(); lab.docker_network_rm(net)
                require(absent(), 'QUORUM_LAB_CLEANUP_FAILED')
            return {**proof,'cleanup_verified':True,'docker_subnet':subnet,'scope':'isolated-local-docker-qbft'}
    finally:
        lab.GENESIS_CONTAINER, lab.VALIDATOR_CONTAINER_PREFIX, lab.RPC_NODE_CONTAINER, lab.DOCKER_NETWORK = saved


def isolation():
    from tools.hub_legacy_rest_consumer_gate import audit
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp)/'tests.xml'
        process = subprocess.run([sys.executable,'-m','pytest','-q','--noconftest',*ISOLATION_TESTS,'--junitxml',str(xml)],cwd=ROOT,timeout=600)
        require(process.returncode==0 and xml.is_file(), 'ISOLATION_REGRESSIONS_FAILED')
        cases = ET.parse(xml).findall('.//testcase')
        require(len(cases)>=len(ISOLATION_TESTS) and all(not any(c.find(k) is not None for k in ('skipped','failure','error')) for c in cases), 'ISOLATION_REGRESSIONS_INCOMPLETE')
        names = [c.attrib['name'] for c in cases]
        require(all(any(n == s.split('::')[1] or n.startswith(s.split('::')[1]+'[') for n in names) for s in ISOLATION_TESTS), 'ISOLATION_TEST_MISSING')
    census = audit(ROOT)
    require(census['ok'] is True and census['read_only'] is True, 'RETIRED_ROUTE_CONSUMER_AUDIT_FAILED')
    return {'scope':'isolated-regressions-and-repository-consumer-audit','selectors':list(ISOLATION_TESTS),'test_names':names,'consumer_audit_verified':True,'source_references':census['source_files_with_route_strings'],'external_consumers_verified_absent':False}


def valid_proof(report, key):
    """Only accept the actual scoped output, not a generic PASS marker."""
    if report.get('schema') != SCHEMA or report.get('deployed_mutations') is not False or report.get('paid_work') is not False:
        return False
    rows=report.get('results',{})
    def public(n):
        r=rows.get('chain-'+n,{})
        hashes=r.get('genesis_hashes',{})
        return (r.get('network')==n and r.get('chain_id')==NETWORKS[n] and r.get('mother_topology_verified') is True and bool(r.get('controllers')) and set(hashes)=={'public',*r['controllers']} and len(set(hashes.values()))==1 and all(re.fullmatch(r'0x[0-9a-f]{64}',h) for h in hashes.values()) and all(re.fullmatch(r'[0-9a-f]{64}',r.get(k,'')) for k in ('topology_sha256','genesis_artifact_sha256')) and all(r.get('public_smoke_checks',{}).get(k) is True for k in ('canonical_endpoints','hub','chain','contract_registry','contracts','manifest')))
    def advancing_proof(r):
        return (type(r.get('first')) is int and type(r.get('second')) is int and r['second']>r['first'] and all(re.fullmatch(r'0x[0-9a-f]{64}',r.get(k,'')) for k in ('first_hash','second_hash')) and r['first_hash']!=r['second_hash'] and r.get('validator_count',0)>0)
    if key in ('public-mainnet','public-testnet'):
        return public(key.removeprefix('public-'))
    if key=='topology-finality':
        for n in NETWORKS:
            if not public(n): return False
            r=rows['chain-'+n]; f=r.get('finality',{}); codes=r.get('runtime_equivalence',{})
            if not (advancing_proof(f) and f.get('routes')==sorted(r['genesis_hashes']) and f['validator_count']==len(set(r.get('validator_set',[])))): return False
            if not {'hub_credit_bridge_escrow','xlag-bridge-reserve'} <= set(codes): return False
            if not all(re.fullmatch(r'0x[0-9a-f]{40}',v.get('address','')) and re.fullmatch(r'[0-9a-f]{64}',v.get('code_sha256','')) for v in codes.values()): return False
        return rows['chain-mainnet']['genesis_hashes']['public']!=rows['chain-testnet']['genesis_hashes']['public']
    if key=='all-hubs':
        for n,c in NETWORKS.items():
            r=rows.get('hubs-'+n,{}); hubs=r.get('hubs',{}); ids=r.get('members',[])
            if not (r.get('network')==n and r.get('chain_id')==c and r.get('mother_coolify_agree') is True and r.get('entry_verified') is True and ids and sorted(hubs)==ids): return False
            if not all(h['members']==ids and h['version']=='main_computer.stable_hub_topology.v1' and all(h.get('checks',{}).get(k) is True for k in ('healthy','stable_identity','stable_topology','fdb_backend','fdb_cluster_file','fdb_namespace','chain_id','chain_rpc')) for h in hubs.values()): return False
        return True
    if key=='quorum':
        q=rows.get('quorum',{})
        return (q.get('scope')=='isolated-local-docker-qbft' and q.get('chain_id')==42424999 and q.get('validator_count')==4 and q.get('cleanup_verified') is True and type(q.get('one_down_before')) is int and q.get('one_down_after',-1)>q['one_down_before'] and type(q.get('two_down_before')) is int and q['two_down_before']==q.get('two_down_after') and q.get('recovered_height',-1)>q['two_down_after'] and advancing_proof(q.get('all_four_finality',{})) and q['all_four_finality']['validator_count']==4 and q['all_four_finality'].get('routes')==['0','1','2','3'])
    if key=='isolation':
        r=rows.get('isolation',{})
        return (r.get('scope')=='isolated-regressions-and-repository-consumer-audit' and r.get('selectors')==list(ISOLATION_TESTS) and r.get('consumer_audit_verified') is True and r.get('source_references',0)>0 and all(any(n==s.split('::')[1] or n.startswith(s.split('::')[1]+'[') for n in r.get('test_names',[])) for s in ISOLATION_TESTS))
    return False


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--suite',choices=('all','live','quorum','isolation'),default='all')
    p.add_argument('--mother-state-root',type=Path,default=None,
                   help='bound external operator Mother state root (runtime/state); '
                        'defaults to candidate-local runtime/state')
    args=p.parse_args(argv)
    path=ROOT/BASE/f'{args.suite}.json'; path.parent.mkdir(parents=True,exist_ok=True)
    report={'schema':SCHEMA,'deployed_mutations':False,'paid_work':False,'suite':args.suite,
            'external_state_bindings':{'mother_state_root':{
                'kind':'operator-mother-state',
                'bound':args.mother_state_root is not None,
                'root_name':Path(args.mother_state_root).name if args.mother_state_root else 'runtime/state'}},
            'results':{},'errors':{},'limitations':['Genesis hash compared with authoritative controller routes and digest-bound Mother genesis fields; no independent state-trie reconstruction.','Hub version means advertised versioned topology and compatible protocol, not candidate binary attestation.','Retired-route audit covers repository consumers, not arbitrary external clients.']}
    jobs=[]
    if args.suite in ('all','live'):
        for n in NETWORKS: jobs.extend([('chain-'+n,lambda n=n:live_network(n,args.mother_state_root)),('hubs-'+n,lambda n=n:live_hubs(n,args.mother_state_root))])
    if args.suite in ('all','quorum'): jobs.append(('quorum',quorum))
    if args.suite in ('all','isolation'): jobs.append(('isolation',isolation))
    for key,fn in jobs:
        print('FA01',key,'BEGIN',flush=True)
        try:
            report['results'][key]=fn()
            print('FA01',key,'COLLECTED',flush=True)
            for check,value in report['results'][key].items():
                if check.endswith(('_error','_error_location')): print('FA01',key,check,value,flush=True)
        except Exception as exc:
            report['errors'][key]=safe_error(exc)
            print('FA01',key,'INCOMPLETE',safe_error(exc),error_location(exc),flush=True)
        tmp=path.with_suffix('.partial'); tmp.write_text(json.dumps(report,indent=2,sort_keys=True),encoding='utf-8'); tmp.replace(path)
    keys=('public-mainnet','public-testnet','topology-finality','all-hubs') if args.suite=='live' else ('quorum',) if args.suite=='quorum' else ('isolation',) if args.suite=='isolation' else ('public-mainnet','public-testnet','topology-finality','all-hubs','quorum','isolation')
    report['checks']={k:'PASS' if valid_proof(report,k) else 'INCOMPLETE' for k in keys}
    report['status']='PASS_FA01' if all(v=='PASS' for v in report['checks'].values()) else 'INCOMPLETE_FA01'
    tmp=path.with_suffix('.partial'); tmp.write_text(json.dumps(report,indent=2,sort_keys=True),encoding='utf-8'); tmp.replace(path)
    print('FA01',report['status'],'report='+str(path))
    return 0 if report['status']=='PASS_FA01' else 1

if __name__=='__main__':
    raise SystemExit(main())
