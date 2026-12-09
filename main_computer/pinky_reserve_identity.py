"""Resolve the Reserve's Hub credit identity from the genesis contract registry.

The address identifies a treasury ledger account, not a private-key signer.
A local Dev lab may explicitly use a fixture recipient; public networks never
read that override. Network selection is never inferred from a chain ID alone.
"""
from __future__ import annotations

import os
from urllib.parse import urlsplit

from main_computer.contract_config import load_contract_config, get_contract_address, is_evm_address
from main_computer.hub_networks import load_hub_network_registry

RESERVE_ENV = 'MAIN_COMPUTER_RESERVE_WALLET_ADDRESS'  # local Dev lab compatibility only


def _loopback(url):
    parsed = urlsplit(url)
    return (parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', 'localhost', '::1')
            and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment
            and parsed.path in ('', '/'))


def resolve_reserve(network_key, chain_id, *, local_dev_lab=False):
    registry = load_hub_network_registry()
    profile = registry.networks.get(network_key)
    if profile is None or profile.chain_id is None or str(profile.chain_id) != str(chain_id):
        raise ValueError('reserve_network_identity_mismatch')
    override = os.environ.get(RESERVE_ENV, '').strip() if network_key == 'dev' and local_dev_lab else ''
    if override:
        address = override
    else:
        _, config = load_contract_config(network_key, required=True)
        address = get_contract_address(config, 'xlag-bridge-reserve')
    if not is_evm_address(address) or address.lower() == '0x' + '0'*40:
        raise ValueError('reserve_contract_identity_invalid')
    return address.lower()


def reserve_for_binding(binding):
    """Use the reconciled wallet's pinned network and canonical Hub origin."""
    registry = load_hub_network_registry()
    chain = str(binding['chain_id'])
    origin = binding['hub_url']
    local_lab = binding.get('trust_mode') == 'LAB_ONLY' and _loopback(origin)
    if local_lab and str(registry.networks['dev'].chain_id) == chain:
        return resolve_reserve('dev', chain, local_dev_lab=True)
    matches = [p for p in registry.networks.values()
               if str(p.chain_id) == chain and p.hub_url.rstrip('/') == origin.rstrip('/')]
    if len(matches) != 1 or (matches[0].kind in ('mainnet','testnet') and
                            binding.get('trust_mode') not in ('SYSTEM_TLS','TLS_PINNED')):
        raise ValueError('reserve_network_identity_mismatch')
    return resolve_reserve(matches[0].network_key, chain)


def reserve_for_hub(server):
    network = server.topology.network
    if network.get('network_key') in ('mainnet', 'testnet') and network.get('network_key') != network.get('network_kind'):
        raise ValueError('reserve_network_identity_mismatch')
    local_lab = (network.get('network_key') == 'dev' and
                 network.get('network_kind') in ('dev', 'smoke') and
                 server.server_address[0] in ('127.0.0.1','::1'))
    return resolve_reserve(network.get('network_key'), network.get('chain_id'), local_dev_lab=local_lab)
