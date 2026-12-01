from pathlib import Path
import json
import pytest
from tools import chain_hub_functional_acceptance as f
from tools import release_acceptance as r

H1='0x'+'1'*64; H2='0x'+'2'*64; ADDR='0x'+'a'*40; DIG='a'*64


def genesis():
    return {'config':{'chainId':42424240},'timestamp':'0x1','extraData':'0x1234','alloc':{ADDR[2:]:{'code':'0x1234'}}}


def rpc(hash=H1, code='0x1234', chain=42424240):
    def call(method,params):
        if method=='eth_chainId': return hex(chain)
        if method=='eth_getBlockByNumber': return {'number':'0x0','hash':hash,'timestamp':'0x1','extraData':'0x1234'}
        if method=='eth_getCode': return code
        raise AssertionError(method)
    return call


def test_genesis_requires_independent_matching_controller():
    assert f.verify_genesis({'public':rpc(),'coolify-a':rpc()},genesis(),42424240)=={'public':H1,'coolify-a':H1}
    with pytest.raises(ValueError,match='INDEPENDENT_CONTROLLER'):
        f.verify_genesis({'public':rpc()},genesis(),42424240)
    with pytest.raises(ValueError,match='GENESIS_HASH_DISAGREEMENT'):
        f.verify_genesis({'public':rpc(),'coolify-a':rpc(H2)},genesis(),42424240)
    with pytest.raises(ValueError,match='RPC_CHAIN_MISMATCH'):
        f.verify_genesis({'public':rpc(),'coolify-a':rpc(chain=42424241)},genesis(),42424240)


def test_runtime_artifact_equivalence_not_merely_code_presence():
    contracts={'reserve':{'address':ADDR}}
    assert f.runtime_equivalence({'public':rpc(),'coolify-a':rpc()},genesis(),contracts)['reserve']['address']==ADDR
    with pytest.raises(ValueError,match='DEPLOYED_RUNTIME_MISMATCH'):
        f.runtime_equivalence({'public':rpc(code='0x5678')},genesis(),contracts)
    with pytest.raises(ValueError,match='GENESIS_RUNTIME_ARTIFACT_MISSING'):
        f.runtime_equivalence({'public':rpc()},genesis(),{'other':{'address':'0x'+'b'*40}})


def finality_row():
    return {'first':1,'second':2,'first_hash':H1,'second_hash':H2,'validator_count':1,'routes':['coolify-a','public']}


def chain_row(network):
    return {'network':network,'chain_id':f.NETWORKS[network],'mother_topology_verified':True,'controllers':['coolify-a'],'genesis_hashes':{'public':H1 if network=='mainnet' else H2,'coolify-a':H1 if network=='mainnet' else H2},'genesis_artifact_sha256':DIG,'topology_sha256':DIG,'validator_set':[ADDR], 'public_smoke_checks':{k:True for k in ('canonical_endpoints','hub','chain','contract_registry','contracts','manifest')},'finality':finality_row(),'runtime_equivalence':{'xlag-bridge-reserve':{'address':ADDR,'code_sha256':DIG},'hub_credit_bridge_escrow':{'address':'0x'+'b'*40,'code_sha256':DIG}}}


def quorum_row():
    return {'scope':'isolated-local-docker-qbft','chain_id':42424999,'validator_count':4,'one_down_before':1,'one_down_after':2,'two_down_before':3,'two_down_after':3,'recovered_height':4,'all_four_finality':{**finality_row(),'validator_count':4,'routes':['0','1','2','3']},'cleanup_verified':True}


def report(**results): return {'schema':f.SCHEMA,'deployed_mutations':False,'paid_work':False,'results':results}


def test_invalid_partial_evidence_not_passed():
    data=report(quorum=quorum_row()); assert f.valid_proof(data,'quorum')
    data['results']['quorum']['cleanup_verified']=False; assert not f.valid_proof(data,'quorum')
    data=report(**{'chain-mainnet':chain_row('mainnet'),'chain-testnet':chain_row('testnet')})
    assert f.valid_proof(data,'topology-finality')
    del data['results']['chain-testnet']['runtime_equivalence']
    assert not f.valid_proof(data,'topology-finality')
    assert f.valid_proof(data,'public-testnet')


def test_functional_discovery_accepts_scoped_quorum_only(tmp_path):
    path=tmp_path/f.BASE/'quorum.json'; path.parent.mkdir(parents=True); path.write_text(json.dumps(report(quorum=quorum_row())))
    result=r.evaluate_functional(tmp_path)
    assert result['gates']['P0-01']['subgates']['quorum']['status']=='PASS'
    assert result['gates']['P0-01']['subgates']['topology-finality']['status']!='PASS'
    assert result['gates']['P0-01']['status']!='PASS'


def test_current_runtime_does_not_require_archival_genesis_state():
    def pruned(method, params):
        assert method == 'eth_getCode'
        assert params[1] == 'latest'
        return '0x1234'
    assert f.runtime_equivalence({'public':pruned}, genesis(), {'reserve':{'address':ADDR}})
    with pytest.raises(ValueError, match='DEPLOYED_RUNTIME_UNAVAILABLE:reserve:public'):
        f.runtime_equivalence({'public':rpc(code=None)}, genesis(), {'reserve':{'address':ADDR}})


def test_docker_subnet_avoids_existing_and_larger_pools():
    def network(subnet):
        return {'IPAM':{'Config':[{'Subnet':subnet}]}}
    assert f.select_docker_subnet([network('172.29.243.0/24')]) == '172.29.240.0/24'
    assert f.select_docker_subnet([network('172.29.0.0/16'),network('172.16.0.0/16'),network('fd00::/64')]) == '172.17.0.0/24'
    assert f.select_docker_subnet([]) == '172.29.243.0/24'


def test_route_specific_error_codes_are_retained():
    assert f.safe_error(ValueError('DEPLOYED_RUNTIME_UNAVAILABLE:xlag-bridge-reserve:coolify-c')) == 'DEPLOYED_RUNTIME_UNAVAILABLE:xlag-bridge-reserve:coolify-c'
    assert f.safe_error(ValueError('private key abc')) == 'ValueError'
