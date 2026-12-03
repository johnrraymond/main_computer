"""Refresh missing evidence; never replay completed Reserve or resident financial lanes.

Audit is read-only apart from a diagnostic report. Refresh runs isolated tests;
optional, explicitly authorized browser work and Testnet signer readiness are
separate. No Reserve sweep, resident purchase, or Mainnet funding is invoked.
"""
from __future__ import annotations
import argparse
import subprocess
import sys
from tools import fa06_fa08_acceptance as campaign
from tools import release_acceptance as release
from tools import fa10b_native_worker as native_worker
from tools import fa11_native_requester as native_requester

ROOT=campaign.ROOT
BASE=campaign.BASE


def requester_scope():
    from main_computer.hub_interface import resolve_hub_destination
    supported={}
    for net in ('dev','test','testnet','mainnet'):
        destination=resolve_hub_destination({'selectedNetwork':net})
        supported[net]={'protocol':destination.protocol,'legacy_overflow_supported':destination.legacy_overflow_supported}
    return supported


def audit():
    report=release.evaluate_functional(ROOT)
    print('FA10 accepted',f"{report['p0_passed']}/{report['p0_total']}",f"{report['subgates_passed']}/{report['subgates_total']}",flush=True)
    print('FA10B core', f"{report['core_p0_passed']}/{report['core_p0_total']}", 'MetaMask', 'DEFERRED' if report['metamask_deferred'] else report['gates']['P0-15']['status'], flush=True)
    for key in ('fa09-reserve-sweep','fa09-resident-requester'):
        proof=report['evidence'].get(key)
        if proof:
            print('FA10',key,'RETAINED',proof.get('source_provenance','HISTORICAL_SCOPED_ONLY'),flush=True)
        else:
            print('FA10',key,'UNVERIFIED preserve original journal; no repeat payment',flush=True)
    for rejected in report['rejected_reports']:
        print('FA10',rejected.get('key','report'),rejected.get('detail_reason',rejected.get('reason')),flush=True)
    scope=requester_scope()
    boundary_path=ROOT/BASE/'fa10-requester-boundary.json'
    boundary=_read_if_present(boundary_path)
    row={'schema':'mcel.fa10.evidence-reconciliation.v1','generated_at':campaign.stamp(),
         'scope':'read-only-source-and-evidence-audit','financial_operations':False,
         'requester_routes':scope,'isolated_boundary_diagnostic':{'status':boundary.get('status','NOT_RUN'),'live_positive_proven':False},'native_requester_evidence':report['evidence'].get('fa11-native-requester'),
         'p0_11_positive':report['gates']['P0-11']['subgates']['positive'],
         'retained_financial_receipts':{k:report['evidence'][k] for k in ('fa09-reserve-sweep','fa09-resident-requester') if k in report['evidence']},
         'rejected_reports':report['rejected_reports']}
    campaign.save(ROOT/BASE/'fa10-reconciliation.json',row)
    print('FA11 P0-11 native positive',report['gates']['P0-11']['subgates']['positive']['status'],flush=True)
    return report


def run_requester_boundary():
    # Diagnostic only. This fixture validates the guard/charge branch but cannot
    # substitute for actual public Testnet execution through that guard.
    path=ROOT/BASE/'fa10-requester-boundary.json'
    row={'schema':'mcel.fa10.requester-boundary.v1','scope':'isolated-fixture-only',
         'started_at':campaign.stamp(),'live_positive_proven':False,'status':'BLOCKED'}
    try:
        result=campaign.run_tests(('tests/test_fa10_requester_boundary.py',))
        row['tests']=result
        cases=result.get('cases',[])
        if result.get('returncode')==0 and len(cases)==3 and all(c.get('outcome')=='passed' for c in cases):
            row['status']='PASS_ISOLATED_ONLY'
    except Exception as exc:
        row['error_class']=type(exc).__name__
    row['finished_at']=campaign.stamp(); campaign.save(path,row)
    print('FA10 requester-boundary',row['status'],flush=True)
    return row['status']=='PASS_ISOLATED_ONLY'


def refresh(*, authorize_testnet_org_signing=False, authorize_testnet_browser_campaign=False, authorize_requester_browser=False):
    ok=True
    for lane in ('requester','pinky','maintenance'):
        ok=campaign.run_isolated(lane) and ok
    ok=native_worker.run() and ok
    ok=native_requester.run() and ok
    if authorize_testnet_org_signing:
        try: ok=campaign.run_readiness() and ok
        except Exception as exc:
            print('FA10 readiness BLOCKED',type(exc).__name__,flush=True); ok=False
    elif not campaign.valid_readiness(ROOT, _read_if_present(ROOT/BASE/'testnet-readiness.json')):
        print('FA10 readiness requires explicit --authorize-testnet-org-signing',flush=True); ok=False
    if authorize_testnet_browser_campaign or authorize_requester_browser:
        print('FA11 browser policy verification deferred to P0-15; core refresh does not launch browsers',flush=True)
    return ok


def final_metamask(*, authorized=False):
    if not authorized:
        print('FA10B FINAL REFUSED explicit --authorize-metamask-final required', flush=True)
        return False
    report=release.evaluate_functional(ROOT)
    if any(g['status']!='PASS' for key,g in report['gates'].items() if key!='P0-15'):
        print('FA10B FINAL DEFERRED: complete all fourteen core gates first',flush=True)
        return False
    if report['gates']['P0-15']['status']=='PASS':
        print('FA10B FINAL REUSED fresh verified MetaMask campaign',flush=True)
        return True
    # Fresh policy evidence first, then bounded MetaMask work if missing.
    rows=report['gates']['P0-15']['subgates']
    if rows['requester-policy']['status']!='PASS':
        if not _browser('requester-enforcement','--authorize-settings-change'):
            return False
        report=release.evaluate_functional(ROOT)
        if any(g['status']!='PASS' for key,g in report['gates'].items() if key!='P0-15'):
            return False
        rows=report['gates']['P0-15']['subgates']
        if rows['requester-policy']['status']!='PASS':
            print('FA11 FINAL BLOCKED requester policy receipt not admitted',flush=True)
            return False
    if all(rows[k]['status']=='PASS' for k in ('wallet-msk','offer-registration','work-cycle')):
        return True
    return _browser('work-cycle','--marketplace-campaign','--authorize-wallet-signing',
                    '--authorize-worker-offer','--authorize-captain-spend','--authorize-settings-change')


def _read_if_present(path):
    try: return campaign.read(path)
    except (OSError,ValueError): return {}


def _browser(gate,*flags):
    return subprocess.run([sys.executable,'-m','tools.mcel_worker_live_functional_acceptance',
                           '--action','run','--gate',gate,*flags],cwd=ROOT,check=False).returncode==0


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--action',choices=('audit','refresh','metamask-final'),default='audit')
    p.add_argument('--authorize-testnet-org-signing',action='store_true')
    p.add_argument('--authorize-testnet-browser-campaign',action='store_true',
                   help='Deprecated compatibility flag; all browser verification is deferred to P0-15.')
    p.add_argument('--authorize-requester-browser',action='store_true',help='Deprecated compatibility flag; requester browser verification is deferred to P0-15.')
    p.add_argument('--authorize-metamask-final',action='store_true',help='Authorize the separate final bounded FA05 Testnet wallet, offer, Captain spend and settings campaign, after all core gates pass.')
    a=p.parse_args(argv)
    if a.authorize_metamask_final and a.action!='metamask-final':
        p.error('--authorize-metamask-final requires --action metamask-final')
    final_ok=True
    if a.action=='metamask-final':
        final_ok=final_metamask(authorized=a.authorize_metamask_final)
    if a.action=='refresh':
        refresh(authorize_testnet_org_signing=a.authorize_testnet_org_signing,
                authorize_testnet_browser_campaign=a.authorize_testnet_browser_campaign,
                authorize_requester_browser=a.authorize_requester_browser)
    report=audit()
    return 0 if final_ok and report['status']=='PASS_FUNCTIONAL_ACCEPTANCE' else 2


if __name__=='__main__':
    sys.exit(main())
