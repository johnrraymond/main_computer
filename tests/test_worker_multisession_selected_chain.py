"""Exercise the real browser signing function with a mocked EIP-1193 provider.

No wallet, RPC, Hub or network access is required. The Node VM runs the same
mcel-wallet-msk-signing.js that is included in the Worker application.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest


WALLET_JS = Path(__file__).resolve().parents[1] / "main_computer/web/applications/scripts/mcel-wallet-msk-signing.js"
WORKER_JS = Path(__file__).resolve().parents[1] / "main_computer/web/applications/scripts/mcel-marketplace-worker.js"
ADDRESS = "0x0960ae2272cc522e1c7cb8ce7f3d0603cf99d8c4"
NODE = shutil.which("node")


_BROWSER_PROBE = r"""
const fs = require('fs');
const vm = require('vm');
const settings = JSON.parse(process.argv[1]);
const scriptPath = process.argv[2];
let activeChain = BigInt(settings.actualChain);
let activeAccount = settings.actualAccount || settings.walletAddress;
let signCount = 0;
let mutationCount = 0;
let signedMessage = null;
class BrowserProvider {
  async getSigner() {
    return {
      getAddress: async () => activeAccount,
      signMessage: async (message) => {
        signCount++;
        signedMessage = JSON.parse(message);
        if (settings.changeChainDuringSign) activeChain = BigInt(settings.changeChainDuringSign);
        if (settings.changeAccountDuringSign) activeAccount = settings.changeAccountDuringSign;
        return '0x' + '12'.repeat(65);
      }
    };
  }
  async getNetwork() { return {chainId: activeChain}; }
  async send() { mutationCount++; throw new Error('Forbidden network mutation'); }
}
const window = {
  crypto: {
    randomUUID: () => 'deterministic-msk-id',
    getRandomValues: settings.disableSecureRandom ? undefined : (bytes => {
      for (let i = 0; i < bytes.length; i++) bytes[i] = (i * 17 + 73) % 256;
      return bytes;
    })
  },
  location: {origin: 'http://127.0.0.1:8765'},
  ethereum: {request: async () => { mutationCount++; throw new Error('Forbidden chain switch'); }},
  ethers: {BrowserProvider},
};
const context = vm.createContext({window, TextEncoder, Date, Math, console, BigInt});
vm.runInContext(fs.readFileSync(scriptPath, 'utf8'), context, {filename: 'mcel-wallet-msk-signing.js'});
(async () => {
  let result = null, error = null;
  try {
    result = await window.MainComputerWalletLibrary.requestMultiSessionKeySignature({
      requestContext: {wallet_address: settings.walletAddress, chain_id: settings.expectedChain,
        ...(Object.hasOwn(settings, "passId") ? {ring0_pass_id: settings.passId} : {})},
      origin: window.location.origin
    });
  } catch (exc) { error = String(exc.message || exc); }
  process.stdout.write(JSON.stringify({
    result, error, signCount, mutationCount, signedMessage,
    finalChain: '0x' + activeChain.toString(16)
  }));
})().catch(exc => {console.error(exc); process.exit(1)});
"""


def _probe(**updates: object) -> dict:
    if not NODE:
        pytest.skip("Node.js is required to run the actual browser signing code")
    config: dict[str, object] = {
        "actualChain": "0x28757b1",
        "expectedChain": "0x28757b1",
        "walletAddress": ADDRESS,
    }
    config.update(updates)
    proc = subprocess.run(
        [NODE, "-e", _BROWSER_PROBE, json.dumps(config), str(WALLET_JS)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


@pytest.mark.parametrize("chain", ["0x28757b1", "0x28757b0", "0x28757b2"])
def test_signs_exact_selected_chain_without_switching(chain: str) -> None:
    result = _probe(actualChain=chain, expectedChain=chain)
    assert result["error"] is None
    assert result["mutationCount"] == 0
    assert result["signCount"] == 1
    assert result["result"]["chain_id"] == chain
    assert result["result"]["message"]["chain_id"] == chain
    assert result["signedMessage"]["chain_id"] == chain
    slug = result["signedMessage"]["user_slug"]
    assert len(slug) == 64
    assert all(character in "0123456789abcdef" for character in slug)
    assert result["result"]["message"]["user_slug"] == slug
    assert result["result"]["message"]["wallet_address"] == ADDRESS


def test_rejects_wrong_network_without_signing_or_switching() -> None:
    result = _probe(actualChain="0x28757b2", expectedChain="0x28757b1")
    assert "Worker requires 0x28757b1" in result["error"]
    assert result["signCount"] == 0
    assert result["mutationCount"] == 0


@pytest.mark.parametrize("chain", ["", "garbage", "0x0"])
def test_missing_or_invalid_requested_chain_fails_closed(chain: str) -> None:
    result = _probe(expectedChain=chain)
    assert "explicit valid Worker chain_id" in result["error"]
    assert result["signCount"] == 0
    assert result["mutationCount"] == 0


def test_wallet_address_mismatch_rejected_before_signing() -> None:
    result = _probe(actualAccount="0x" + "1" * 40)
    assert "does not match Worker request" in result["error"]
    assert result["signCount"] == 0
    assert result["mutationCount"] == 0


def test_network_change_during_signature_discards_authorization() -> None:
    result = _probe(changeChainDuringSign="0x28757b2")
    assert "changed during multi-session key signing" in result["error"]
    assert result["result"] is None
    assert result["mutationCount"] == 0


def test_account_change_during_signature_discards_authorization() -> None:
    result = _probe(changeAccountDuringSign="0x" + "2" * 40)
    assert "changed during multi-session key signing" in result["error"]
    assert result["result"] is None
    assert result["mutationCount"] == 0


def test_worker_passes_selected_connected_chain_to_signer() -> None:
    source = WORKER_JS.read_text(encoding="utf-8")
    assert "chain_id: workerNormalizeChainIdHex(wallet.chainId)" in source
    assert source.count("walletLibrary.requestMultiSessionKeySignature({") == 2
    assert source.count("requestContext,\n          origin:") == 2


def test_signed_worker_message_satisfies_stable_hub_user_slug_contract() -> None:
    """Exercise the actual JS message builder through the Stable Hub issue path."""
    from types import SimpleNamespace

    from main_computer.multisession_key_signing import build_personal_sign_blob, private_key_to_address
    from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore, StableHubMultiSessionKeyService

    browser_result = _probe()
    assert browser_result["error"] is None
    private_key = "0x" + "11" * 32
    address = private_key_to_address(private_key)
    message = dict(browser_result["signedMessage"])
    message["wallet_address"] = address
    signed_request = build_personal_sign_blob(
        message=message,
        private_key=private_key,
        wallet_address=address,
        chain_id="42424241",
    )
    service = StableHubMultiSessionKeyService(
        topology=SimpleNamespace(network={"chain_id": 42424241}, cluster_id="test-cluster"),
        hub_id="testnet-hub1",
        store=InMemoryStableMultiSessionKeyStore(),
    )
    issued = service.request_key({"signed_request": signed_request})
    assert issued["ok"] is True
    assert issued["key"]["status"] == "active"
    assert issued["key"]["user_slug"] == message["user_slug"]
    assert issued["key"]["chain_id"] == "42424241"


def test_browser_signer_refuses_missing_secure_randomness() -> None:
    """The protocol never substitutes a predictable slug for secure entropy."""
    result = _probe(disableSecureRandom=True)
    assert "Secure browser randomness is required" in result["error"]
    assert result["result"] is None
    assert result["signCount"] == 0


def test_ring0_pass_id_committed_to_signed_message():
    pass_id = "r0p-" + "a" * 64
    result = _probe(passId=pass_id)
    assert result["error"] is None
    assert result["signedMessage"]["ring0_pass_id"] == pass_id
    assert result["result"]["message"]["ring0_pass_id"] == pass_id
    assert "credential" not in result["signedMessage"]
    assert result["signCount"] == 1
    assert "ring0_pass_id" not in _probe()["signedMessage"]


def test_invalid_ring0_pass_id_refused_before_signature():
    result = _probe(passId="invalid")
    assert result["result"] is None
    assert result["signCount"] == 0


def test_worker_ring0_file_import_and_submission_keep_credential_out_of_signature():
    if not NODE:
        pytest.skip("Node.js is required")
    probe = r"""
const fs=require("fs"), vm=require("vm");
const pass={schema:"main-computer.ring0-pass.v1",ring:0,network:"dev",
  chain_id:42424242,wallet_address:"0x"+"a".repeat(40),
  pass_id:"r0p-"+"b".repeat(64),credential:"c".repeat(64)};
let handlers={},submitted=null,signContext=null,removed=false,cancel=false;
const input={files:[{size:500,text:async()=>JSON.stringify(pass)}],
  addEventListener:(name,fn)=>handlers[name]=fn,
  click:()=>handlers[cancel?"cancel":"change"](),
  remove:()=>{removed=true}};
const document={createElement:()=>input,body:{append:()=>{}}};
const window={location:{origin:"http://localhost"},MainComputerWalletLibrary:{
  requestMultiSessionKeySignature:async ({requestContext})=>{
    signContext=requestContext;
    return {message:{ring0_pass_id:requestContext.ring0_pass_id}};
  }
}};
const logs=[];
const context=vm.createContext({window,document,pass,console:{
 info:(...args)=>logs.push(args),error:(...args)=>logs.push(args)}});
vm.runInContext(fs.readFileSync(process.argv[1],"utf8"),context);
vm.runInContext(`
  loadWorkerBridgeState=()=>{};
  workerActiveMultisessionKey=()=>null;
  workerBridgeState.wallet={connected:true,address:pass.wallet_address,chainId:"0x28757b2"};
  workerNetworkSession.selected_network="dev";
  workerNetworkSession.requested_ring="0";
  workerSelectedHubUrl=()=>"http://127.0.0.1:12345";
  workerBuildMultisessionRequestContext=()=>({wallet_address:pass.wallet_address,chain_id:"0x28757b2"});
  renderWorkerBridgeReadiness=()=>{};
  workerPublishWalletStatus=()=>{};
  workerStoreIssuedMultisessionKey=()=>({id:"fixture"});
`,context);
context.capture=(path,body)=>{submitted={path,body};return {ok:true,assigned_ring:0};};
vm.runInContext("workerPostJson=async (path,body)=>capture(path,body)",context);
(async()=>{
 const selected=await vm.runInContext("workerChooseRing0Pass()",context);
 context.selected=selected;
 await vm.runInContext("requestWorkerMultisessionKey(undefined,selected)",context);
 if(!removed || submitted.body.ring0_pass.credential!==pass.credential ||
    submitted.body.signed_request.message.ring0_pass_id!==pass.pass_id ||
    JSON.stringify(signContext).includes(pass.credential) ||
    JSON.stringify(logs).includes(pass.credential)) throw Error("invalid private import flow");
 cancel=true;removed=false;
 const cancelled=await vm.runInContext("workerChooseRing0Pass()",context);
 if(cancelled!==null||!removed)throw Error("cancel did not discard selection");
 process.stdout.write("PASS");
})().catch(e=>{console.error(e);process.exit(1)});
"""
    proc = subprocess.run([NODE, "-e", probe, str(WORKER_JS)],
                          capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "PASS"
