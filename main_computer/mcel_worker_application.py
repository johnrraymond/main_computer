"""Canonical MCEL Worker with retained marketplace wallet operations.

The canonical Worker UI now selects this semantic view by default. Marketplace
signing, wallet/MSK management, and runtime APIs retain the established backend.
The canonical route has no legacy SPA rollback.
"""
from __future__ import annotations

import json
from pathlib import Path

from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_applications_registry import attach_inert_presentation
from main_computer.mcel_knowledge.semantic_composition import (
    P3_POLICY, synthesize_composition, verify_composition,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("mcel_apps/worker/application.js")
STYLE = Path("main_computer/web/applications/styles/mcel-semantic-workbench.css")
ASSETS = (
    "main_computer/web/applications/scripts/mcel-diagnostic-early-bootstrap.js",
    "main_computer/web/applications/scripts/mcel-semantic-layout-inference.js",
    "main_computer/web/applications/scripts/mcel-semantic-value-updaters.js",
    "main_computer/web/applications/scripts/mcel-resource-navigation.js",
    "main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js",
    "main_computer/web/applications/scripts/mcel-semantic-worker-ports.js",
    "main_computer/web/applications/scripts/mcel-marketplace-worker.js",
    "main_computer/web/applications/scripts/mcel-wallet-msk-signing.js",
)


class WorkerSemanticApplicationError(ValueError):
    pass


def compile_worker_application(repo: Path = ROOT) -> tuple[dict, dict]:
    if (repo / SOURCE.with_name("application.html")).exists():
        raise WorkerSemanticApplicationError("Native Worker must not supply an authored HTML layout")
    report = compile_dsl_application(repo / SOURCE)
    if not report.valid or report.normalized_ir is None:
        raise WorkerSemanticApplicationError("Invalid Worker semantic source: " + str(report.diagnostics))
    ir = report.normalized_ir
    surface, = ir.get("surfaces") or [None]
    if (ir.get("application", {}).get("appId") != "worker" or ir.get("layouts") or
            not surface or surface.get("purpose") != "manage" or
            surface.get("interfaceIntent", {}).get("hierarchy") or surface.get("htmlBindings")):
        raise WorkerSemanticApplicationError("Worker must use native generated MCEL presentation")
    capabilities = {cap["id"]: cap for cap in ir.get("capabilities", [])}
    if set(capabilities) != {"capability:worker-observer", "capability:worker-hub-choice-control",
                             "capability:worker-destination-control", "capability:worker-policy-control",
                             "capability:worker-slh-target-control", "capability:worker-marketplace-observer",
                             "capability:worker-marketplace-settings", "capability:worker-marketplace-actions", "capability:worker-enrollment", "capability:worker-wallet-observer", "capability:worker-wallet-control",
                             "capability:worker-calibration-control"}:
        raise WorkerSemanticApplicationError("Worker migration may not invent external authorities")
    risks = {"capability:worker-observer": "external-read",
             "capability:worker-hub-choice-control": "consequential",
             "capability:worker-destination-control": "consequential",
             "capability:worker-policy-control": "consequential",
             "capability:worker-slh-target-control": "consequential",
             "capability:worker-marketplace-observer": "external-read",
             "capability:worker-marketplace-settings": "consequential",
             "capability:worker-marketplace-actions": "consequential",
             "capability:worker-enrollment": "consequential",
             "capability:worker-wallet-observer": "external-read",
             "capability:worker-wallet-control": "consequential",
             "capability:worker-calibration-control": "consequential"}
    if any(capabilities[key].get("risk") != risk for key, risk in risks.items()):
        raise WorkerSemanticApplicationError("Worker capability risk mismatch")
    try:
        composition = synthesize_composition(ir, policy=P3_POLICY)
        verify_composition(ir, composition)
    except ValueError as exc:
        raise WorkerSemanticApplicationError("Worker semantic composition rejected: " + str(exc)) from exc
    return ir, composition


def _script(repo: Path, relative: str) -> str:
    source = (repo / relative).read_text(encoding="utf-8")
    if "</script" in source.lower():
        raise WorkerSemanticApplicationError("Unsafe Worker script asset")
    return "<script>\n" + source + "\n</script>"


def render_worker_page(repo: Path = ROOT, *, canonical: bool = False) -> str:
    ir, composition = compile_worker_application(repo)
    payload = json.dumps({"ir": ir, "composition": composition},
                         separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")
    css = (repo / STYLE).read_text(encoding="utf-8")
    if "</style" in css.lower():
        raise WorkerSemanticApplicationError("Unsafe Worker stylesheet")
    scripts = "".join(_script(repo, path) for path in ASSETS)
    page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Worker · MCEL candidate</title><style>{css}
.mcel-worker-hub-selection-status {{display:block;font-size:12px;padding:5px 0;overflow-wrap:anywhere;}}
.mcel-worker-hub-selection-status[data-error="true"] {{color:var(--mcel-theme-error,inherit);}}
</style></head>
<body class="mcel-workbench-page" data-mcel-worker-phase="candidate">
<div id="mcel-workbench" aria-label="MCEL generated Worker workspace"></div>
<p id="mcel-workbench-status" role="status">Compiling Worker semantics</p>
<script type="application/json" id="mcel-generated-data">{payload}</script>
{scripts}
<script>(function(){{"use strict";
const status=document.getElementById("mcel-workbench-status");
try{{
  const data=JSON.parse(document.getElementById("mcel-generated-data").textContent);
  const port=McelSemanticWorkerPorts.create({{appId:data.ir.application.appId}});
  let workerContextSelection=false;
  const app=McelSemanticOperationalRuntime.mount(document.getElementById("mcel-workbench"),
    data.ir,{{capabilities:port,composition:data.composition,presentation:"expert",workerWorkspaceAddress:window.location.pathname==="/applications/worker",workerContextSelection:()=>workerContextSelection}});
  window.__mcelWorker=Object.freeze({{app,appId:data.ir.application.appId,
    composition:data.composition}});
  const hubTask=document.querySelector('[data-mcel-node="surface-node:worker.hub-radio-group"]')
    ?.closest('[data-mcel-region]');
  if(!hubTask)throw Error("MCEL_WORKER:hub-task-missing");
  const hubChoiceStatus=document.createElement("output");
  hubChoiceStatus.className="mcel-worker-hub-selection-status";
  hubChoiceStatus.setAttribute("role","status");
  hubChoiceStatus.setAttribute("aria-live","polite");
  hubTask.append(hubChoiceStatus);
  const reportChoice=(message,failed=false)=>{{
    hubChoiceStatus.textContent=message;
    hubChoiceStatus.dataset.error=String(failed);
    status.textContent=message;
  }};
  if(typeof initWorkerWalletAuthority!=="function")throw Error("MCEL_WORKER:wallet-controller-missing");
  const walletAuthority=window.McelWorkerWalletAuthority;
  let walletReading=false,walletDirty=false,walletDisposed=false;
  let walletGuardObservedAt=0;
  const walletReadKeys=["guards", "session-reason", "faucet-reason", "key-reason", "funding-reason", "readiness", "faucet-result", "emails", "wallets", "recovery-result", "key-result", "balances", "funding-result"];
  const projectWallet=async()=>{{
    if(walletDisposed)return;
    walletDirty=true;
    if(walletReading)return;
    walletReading=true;
    try{{
      while(walletDirty&&!walletDisposed){{
        walletDirty=false;
        const snapshot=port.walletObservation();
        for(const key of walletReadKeys){{
          if(walletDisposed)return;
          // The runtime expires derived observations independently of value changes.
          const refreshGuard=key==="guards" && Date.now()-walletGuardObservedAt>=25000;
          if(!refreshGuard && JSON.stringify(app.readState("state:wallet-"+key))===JSON.stringify(snapshot[key]))continue;
          const result=await app.execute("intent:wallet-read-"+key);
          if(result?.disposition!=="completed")throw Error("Wallet observation refused: "+key+": "+String(result?.reason||result?.disposition));
          if(key==="guards")walletGuardObservedAt=Date.now();
        }}
      }}
    }}catch(error){{status.textContent="Wallet observation failed: "+String(error?.message||error);}}
    finally{{walletReading=false;}}
  }};
  const unsubscribeWallet=walletAuthority.subscribe(()=>void projectWallet());
  const refreshWalletContext=()=>{{
    void projectWallet();
    if(app.readState("state:worker-view")==="hub-choice" && ["mainnet","testnet","test","dev"].includes(app.readState("state:selected-network")))
      void walletAuthority.refreshContext().catch(error=>{{status.textContent=String(error?.message||error);}});
  }};
  initWorkerWalletAuthority();
  const guardMonitor=setInterval(()=>{{
    if(document.visibilityState==="visible" && app.readState("state:worker-view")==="hub-choice")void projectWallet();
  }},10000);
  const resumeWalletGuards=()=>{{if(document.visibilityState==="visible")void projectWallet();}};
  document.addEventListener("visibilitychange",resumeWalletGuards);
  app.onDispose(()=>{{walletDisposed=true;clearInterval(guardMonitor);document.removeEventListener("visibilitychange",resumeWalletGuards);unsubscribeWallet();walletAuthority.dispose();}});
  // A Hub radio choice is both the local view selection and its explicit
  // canonical operation. Initial observation replays without a mutation.
  let syncingObserved=false;
  let committing=false;
  let desiredChoice=null;
  let localChoiceRevision=0;
  const chooseObserved=async(network,expectedRevision=null)=>{{
    if(expectedRevision!==null && localChoiceRevision!==expectedRevision)return;
    const available=port.lastObservation()?.destinations||[];
    if(!available.some(row=>row.network===network))return;
    if(expectedRevision!==null && (committing||desiredChoice!==null))return;
    syncingObserved=true;workerContextSelection=true;
    try{{ await app.execute("intent:choose-network",{{key:network}},"worker-context-observation"); refreshWalletContext(); }}
    finally{{ syncingObserved=false;workerContextSelection=false; }}
  }};
  const identityPreferenceKey="mcel.worker.selected-identity.v1";
  // Identity inventory observation is independent of Hub observation and
  // must recover from startup races. Never silently turn a failed read into
  // an empty/verified identity directory.
  let identityLeaving=false;
  const identityActive=()=>!identityLeaving &&
    document.getElementById("mcel-workbench")?.hasAttribute("data-mcel-semantic-operational");
  // Superseded observations are not service failures. Reconcile once before
  // returning a neutral outcome to the bounded recovery scheduler.
  const readIdentity=async intent=>{{
    let receipt=await app.execute(intent);
    if(receipt?.disposition==="superseded" && identityActive())
      receipt=await app.execute(intent);
    return receipt;
  }};
  const refreshIdentities=async()=>{{
    const statusRead=await readIdentity("intent:refresh-identity-status");
    if(!identityActive() || statusRead?.disposition==="superseded")return null;
    if(statusRead?.disposition!=="completed")
      throw Error("identity-status-"+String(statusRead?.reason||statusRead?.disposition||"unverified"));
    const inventory=await readIdentity("intent:refresh-identities");
    if(!identityActive() || inventory?.disposition==="superseded")return null;
    if(inventory?.disposition!=="completed")
      throw Error("identity-inventory-"+String(inventory?.reason||inventory?.disposition||"unverified"));
    const observed=port.lastIdentityObservation();
    const records=app.readState("state:local-identities");
    const state=app.readState("state:local-identity-status");
    if(observed?.state!=="AVAILABLE" || state?.state!=="AVAILABLE" ||
       !Array.isArray(records) || records.length!==observed.identities.length)
      throw Error("identity-state-not-published");
    const selected=app.readState("state:selected-local-identity")||"";
    const valid=observed.identities.some(row=>row.deviceId===selected);
    if(selected && !valid){{
      await app.execute("intent:choose-identity",{{key:""}});
    }}
    if(!selected){{
      let remembered="";
      try{{remembered=window.sessionStorage?.getItem(identityPreferenceKey)||"";}}catch(_){{}}
      if(remembered && observed.identities.some(row=>row.deviceId===remembered))
        await app.execute("intent:choose-identity",{{key:remembered}});
    }}
    return true;
  }};
  const identityRetryDelays=[250,750,1500,3000,6000,12000];
  let identityRetryCount=0,identityContentionCount=0;
  let identityRetryTimer=null;
  let identityReadInFlight=false;
  let identityReady=false;
  const identityDiagnostic=(reason)=>{{
    const category=String(reason?.message||reason||"unknown")
      .replace(/[^A-Za-z0-9:_-]/g,"_").slice(0,160);
    console.warn("MCEL_WORKER_IDENTITY_REFRESH",{{attempt:identityRetryCount+1,category}});
    status.dataset.error="true";
    status.textContent="Worker identity inventory unavailable ("+category+"); retrying. No authentication assumed.";
  }};
  const attemptIdentityRefresh=async()=>{{
    if(!identityActive() || identityReadInFlight)return;
    identityReadInFlight=true;
    if(identityRetryTimer!==null){{clearTimeout(identityRetryTimer);identityRetryTimer=null;}}
    try{{
      const result=await refreshIdentities();
      if(!identityActive())return;
      if(result===null){{
        if(identityContentionCount<identityRetryDelays.length){{
          const delay=identityRetryDelays[identityContentionCount++];
          identityRetryTimer=setTimeout(()=>{{identityRetryTimer=null;void attemptIdentityRefresh();}},delay);
        }}
        return;
      }}
      identityContentionCount=0;
      identityReady=true;
      identityRetryCount=0;
      status.dataset.error="false";
      status.textContent="Worker identities observed. SLH/SEH access is not authenticated.";
    }}catch(error){{
      if(!identityActive())return;
      identityReady=false;
      identityDiagnostic(error);
      if(identityRetryCount<identityRetryDelays.length){{
        const delay=identityRetryDelays[identityRetryCount++];
        identityRetryTimer=setTimeout(()=>{{identityRetryTimer=null;void attemptIdentityRefresh();}},delay);
      }}else{{
        status.textContent="Worker identity refresh exhausted retries. Reopen the Worker or return to this tab to retry.";
      }}
    }}finally{{identityReadInFlight=false;}}
  }};
  const resumeIdentityRefresh=()=>{{
    if(identityActive() && !identityReady && !identityReadInFlight && identityRetryTimer===null){{
      identityRetryCount=0;identityContentionCount=0;
      void attemptIdentityRefresh();
    }}
  }};
  window.addEventListener("pageshow",resumeIdentityRefresh);
  document.addEventListener("visibilitychange",()=>{{
    if(document.visibilityState==="visible")resumeIdentityRefresh();
  }});
  const refresh=async({{resetSelection=false}}={{}})=>{{
    let complete=true;
    const revisionAtStart=localChoiceRevision;
    const view=app.readState("state:worker-view");
    if(resetSelection || view==="hub-choice" && !app.readState("state:selected-network")){{
      const choices=await app.execute("intent:refresh-destinations",{{}},"worker-context-observation");
      const destination=await app.execute("intent:refresh-destination",{{}},"worker-context-observation");
      complete=choices?.disposition==="completed" && destination?.disposition==="completed";
      const observed=port.lastObservation();
      const network=observed?.hubChoice;
      if(complete && revisionAtStart===localChoiceRevision &&
          observed?.destinations?.some(row=>row.network===network))
        await chooseObserved(network,revisionAtStart);
    }}
    if(view==="worker"){{
      const runtime=await app.execute("intent:refresh-runtime");
      const policy=await app.execute("intent:refresh-policy");
      const seller=await app.execute("intent:refresh-seller");
      const marketplace=await app.execute("intent:refresh-marketplace-status");
      const marketValues=await app.execute("intent:refresh-market-values");
      const calibrationObserved=await refreshCalibration();
      complete=complete && runtime?.disposition==="completed" && policy?.disposition==="completed" &&
        seller?.disposition==="completed" && marketplace?.disposition==="completed" &&
        marketValues?.disposition==="completed" && calibrationObserved;
    }} else if(view==="defaults"){{
      const policy=await app.execute("intent:refresh-policy");
      const seller=await app.execute("intent:refresh-seller");
      const requester=await app.execute("intent:refresh-requester");
      const marketValues=await app.execute("intent:refresh-market-values");
      complete=complete && policy?.disposition==="completed" && seller?.disposition==="completed" &&
        requester?.disposition==="completed" && marketValues?.disposition==="completed";
    }} else if(view==="requester"){{
      const requester=await app.execute("intent:refresh-requester");
      complete=complete && requester?.disposition==="completed";
    }} else if(view==="hub-choice" && app.readState("state:selected-network")==="slh"){{
      const slh=await app.execute("intent:refresh-slh-target");
      complete=complete && slh?.disposition==="completed";
    }}
    // A Hub observation must not erase an identity-startup failure diagnostic.
    if(status.dataset.error!=="true") status.textContent=complete
      ? "Worker context observed. Hub selection is not authentication or enrollment."
      : "Worker observation incomplete; no authorization assumed.";
  }};
  let refreshing=false;
  const refreshFromSelection=()=>{{
    if(refreshing || committing)return;
    refreshing=true;
    void refresh().catch(()=>{{status.textContent="Worker observation unavailable; no Worker mutation attempted.";}})
      .finally(()=>{{refreshing=false;}});
  }};
  const commitChoice=async()=>{{
    if(committing)return;
    committing=true;
    let failed=false;
    try{{
      while(desiredChoice!==null){{
        const choice=desiredChoice;
        desiredChoice=null;
        const saved=port.lastObservation();
        if(saved?.hubChoice===choice)continue;
        reportChoice("Saving Hub choice: "+choice+"…");
        const receipt=await app.execute("intent:commit-hub-choice");
        if(receipt?.disposition!=="completed"){{
          failed=true;
          if(desiredChoice===null){{
            await chooseObserved(port.lastObservation()?.hubChoice||"none");
            reportChoice("Hub change refused; previous choice retained: "+
              String(receipt?.reason||receipt?.disposition||"unverified"),true);
          }}
          continue;
        }}
        // The capability port verifies the canonical write's postcondition.
        // A stale result cannot overwrite a newer queued radio selection.
        failed=false;
        if(desiredChoice===null){{
          reportChoice("Hub choice saved. Connection and identity must be verified separately.");
        }}
      }}
    }}catch(error){{
      failed=true;
      reportChoice("Hub choice failed: "+String(error?.message||error),true);
      if(desiredChoice===null){{
        try{{await chooseObserved(port.lastObservation()?.hubChoice||"none");}}catch(_){{}}
      }}
    }}finally{{
      committing=false;
      if(desiredChoice!==null)void commitChoice();
      else if(!failed && app.readState("state:selected-network")==="slh")refreshFromSelection();
    }}
  }};
  document.getElementById("mcel-workbench").addEventListener("mcel:collection-selection",event=>{{
    if(event.detail?.intentId==="intent:choose-identity"){{
      const deviceId=app.readState("state:selected-local-identity")||"";
      const known=port.lastIdentityObservation();
      if(deviceId && (known?.state!=="AVAILABLE" ||
          !known.identities.some(row=>row.deviceId===deviceId))){{
        void app.execute("intent:choose-identity",{{key:""}});
        status.textContent="Identity selection refused: local identity not verified.";
        return;
      }}
      try{{
        if(deviceId)window.sessionStorage?.setItem(identityPreferenceKey,deviceId);
        else window.sessionStorage?.removeItem(identityPreferenceKey);
      }}catch(_){{}}
      status.textContent=deviceId
        ? "Identity selected. SLH/SEH access still requires a separate enrollment and authentication."
        : "No Worker identity selected; access remains unverified.";
      return;
    }}
    if(event.detail?.intentId!=="intent:choose-network")return;
    refreshWalletContext(); // project the selected Hub immediately, before persistence settles
    if(syncingObserved)return;
    ++localChoiceRevision;
    const choice=event.detail?.value;
    if(!port.lastObservation()?.destinations?.some(row=>row.network===choice))return;
    desiredChoice=choice;
    void commitChoice();
  }});
  document.getElementById("mcel-workbench").addEventListener("mcel:parity-operation",event=>{{
    if(event.detail?.phase==="settled" && event.detail?.intentId==="intent:wallet-request-ring0-key"){{
      const slot=document.querySelector('[data-mcel-node="surface-node:worker.wallet-request-ring0-key"]');
      if(slot){{
        let output=slot.querySelector("[data-ring0-request-status]");
        if(!output){{output=document.createElement("output");output.setAttribute("data-ring0-request-status","");output.setAttribute("role","status");slot.append(output);}}
        const receipt=app.receipts().filter(r=>r.intentId==="intent:wallet-request-ring0-key").at(-1);
        output.textContent=["failed","refused-before-attempt"].includes(event.detail.disposition)
          ? (receipt?.reason==="operational-condition-not-satisfied" ? "Ring 0 request unavailable: check the connected Hub, wallet, requested ring and active key." : "Ring 0 request refused. Review the prerequisite and key status.") : "";
      }}
    }}
    if(event.detail?.phase==="settled" &&
       ["intent:calibrate-worker","intent:cancel-calibration"].includes(event.detail?.intentId))
      void refreshCalibration();
    if(event.detail?.phase!=="settled" || !( ["completed","selected"].includes(event.detail?.disposition)) || refreshing)return;
    const intent=event.detail?.intentId;
    if(intent==="intent:switch-view") refreshWalletContext();
    if(["intent:select-destination","intent:retry-hub","intent:disconnect"].includes(intent)) refreshWalletContext();
    if(["intent:switch-view","intent:save-policy","intent:save-slh-target",
        "intent:save-seller","intent:save-requester","intent:register-offer",
        "intent:work-now","intent:finish-work-now","intent:pause-selling",
        "intent:retry-hub","intent:disconnect"].includes(intent))
      refreshFromSelection();
    // The ring form binds its verified capability result directly to destination.
  }});
  // Live Work Now countdown and supervisor evidence are observed through the
  // existing read-only MCEL capability. Refresh a running countdown every five
  // seconds, otherwise sample the Worker once per thirty seconds. A hidden
  // frame never polls. This neither starts work nor changes marketplace state.
  let monitorTick=0;
  let marketplaceReadBusy=false;
  const monitorMarketplace=()=>{{
    if(document.visibilityState==="hidden"||
       app.readState("state:worker-view")!=="worker"||marketplaceReadBusy)return;
    const current=app.readState("state:marketplace-status");
    if(current?.workNowState!=="ACTIVE" && ++monitorTick%6!==0)return;
    marketplaceReadBusy=true;
    void app.execute("intent:refresh-marketplace-status")
      .catch(()=>{{}}).finally(()=>{{marketplaceReadBusy=false;}});
  }};
  const marketplaceMonitor=setInterval(monitorMarketplace,5000);
  // Poll observed lifecycle even when the previous observation was idle.
  // A second tab can start a run; polling is single-flight and a command
  // settlement queues a fresh observation if a previous read is in flight.
  let calibrationRead=null, calibrationReadAgain=false, calibrationDisposed=false;
  function refreshCalibration(){{
    if(calibrationDisposed)return Promise.resolve(false);
    if(calibrationRead){{calibrationReadAgain=true;return calibrationRead;}}
    calibrationRead=(async()=>{{
      let complete=false;
      do{{
        calibrationReadAgain=false;
        const progress=await app.execute("intent:refresh-calibration-progress");
        const dial=await app.execute("intent:refresh-calibration-dial");
        const behavior=await app.execute("intent:refresh-observed-behavior");
        const view=await app.execute("intent:refresh-progress-view");
        complete=progress?.disposition==="completed" && dial?.disposition==="completed" && behavior?.disposition==="completed" && view?.disposition==="completed";
      }}while(calibrationReadAgain && !calibrationDisposed);
      return complete;
    }})().catch(()=>false).finally(()=>{{calibrationRead=null;}});
    return calibrationRead;
  }}
  const calibrationMonitor=setInterval(()=>{{
    if(document.visibilityState!=="hidden" &&
       app.readState("state:worker-view")==="worker" && !calibrationRead)
      void refreshCalibration();
  }},2000);
  app.onDispose(()=>{{
    clearInterval(marketplaceMonitor);clearInterval(calibrationMonitor);calibrationDisposed=true;identityLeaving=true;
    if(identityRetryTimer!==null)clearTimeout(identityRetryTimer);
    identityRetryTimer=null;
  }});
  // Run after the semantic mount has committed its DOM and state bindings.
  // Do not chain the Hub observation behind identity initialization: either
  // reader can fail independently and both retain their own recovery path.
  const launchInitialReads=()=>{{
    void attemptIdentityRefresh();
    void refresh({{resetSelection:true}}).catch(()=>{{
      status.textContent="Worker observation unavailable; no Worker mutation attempted.";
    }});
  }};
  if(typeof window.requestAnimationFrame==="function")
    window.requestAnimationFrame(()=>window.requestAnimationFrame(launchInitialReads));
  else setTimeout(launchInitialReads,0);
}}catch(error){{
  status.textContent="Worker MCEL mount refused: "+String(error?.message||error);
  document.body.dataset.mcelWorkerPhase="refused";
}}
}})();</script>
</body></html>'''
    if canonical:
        page = page.replace('<title>Worker · MCEL candidate</title>',
                            '<title>Worker · MCEL</title>', 1)
        page = page.replace('data-mcel-worker-phase="candidate"',
                            'data-mcel-worker-phase="promoted"', 1)
    return attach_inert_presentation(page, repo, 'worker', 'mcel-workbench',
                                     promoted=True, semantic_candidate=not canonical)
