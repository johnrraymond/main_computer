"""Export and publish the exact NJHE12A gameplay-trained affine research model."""
from __future__ import annotations
import argparse, hashlib, json, math, shutil, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
import publish_affine as P

HERE=Path(__file__).resolve().parent
ROOT=P.ROOT
REPO='johnrraymond/NanoJev-HE-Affine-Residual'
TAG='njhe12a-gameplay-residual-20261216'
RUN='run-20261216T042239Z-b63ca00e'
MODEL_SHA='fe575fbb9b864c5239d831155ac01950af3a4726dfca340249873356974062e1'
RESIDUAL_SHA='70d7e34bbe37abbaf4370ab0f82ec74694a0cddde0c691d6850f9f2074b9e277'
PACK_SHA='0e289f98032038ffc09fcf7f789736f135bd632250125b1fc82c2ffe986ebff6'
PARENT_MANIFEST_SHA='05986f6335119b12580389bfa4edd87d0c1722b018c2bd2eb9881c47847a2f9b'
REPORT_SEMANTIC_SHA='135552a7c6d8457a70f936fbd8e48a57ea5102d14ed6cb221d0cccdd82279654'
TRAIN=[62029100,62029101,62029102,62029103]
TEST=[62029120,62029121]
FILES=('model.npz','residual.npz','residual-manifest.json','base-model.npz','source-candidate.npz','release.json','README.md','LICENSE','inference.py','rewrite.py','directional.py','live_he.py')
need,sha,read,write,checked=P.need,P.sha,P.read,P.write,P.checked


def arrays(path):
    with np.load(path,allow_pickle=False) as z:return {k:z[k] for k in z.files}


def verify_fusion(base,model,residual):
    b,t,d=map(arrays,(base,model,residual))
    need(set(b)==set(t)=={'weights','bias','u','q','powers'} and set(d)=={'delta'},'ARRAY_KEYS')
    need(b['weights'].shape==t['weights'].shape==(3,2048) and d['delta'].shape==(2048,) and b['bias'].shape==(3,) and b['u'].shape==(0,2048) and b['q'].shape==b['powers'].shape==(0,) and all(np.isfinite(x).all() for p in (b,t,d) for x in p.values()),'AFFINE_SHAPE')
    need(np.array_equal(b['weights']+d['delta'][None,:],t['weights']) and all(np.array_equal(b[k],t[k]) for k in b if k!='weights'),'RESIDUAL_FUSION')
    need(np.allclose(t['weights'][1:]-t['weights'][0],b['weights'][1:]-b['weights'][0],rtol=1e-10,atol=1e-10),'DIRECTIONAL_CONTRAST_DRIFT')
    return t


def audit_he(folder,model_path,world):
    p=arrays(model_path);a=world['he'];digest=sha(model_path)
    need(world['encryptedDuringGame'] is True and world['clearFallbacks']==0 and world['physicalBackboneForwards']==0 and a['setup']['model_sha256']==digest,'LIVE_HE_IDENTITY')
    need(sha(folder/'model.npz')==digest and read(folder/'ready.json')==a['setup'],'HE_ENGINE_BINDING')
    count=0;maxerr=0.
    for i in range(a['batches']):
        path=folder/f'{i:06}.npz';r=read(folder/f'{i:06}.json');need(r['status']=='PASS' and r['sequence']==i and r['input_sha256']==sha(path) and r['model_sha256']==digest,'HE_RECEIPT_IDENTITY')
        z=arrays(path);x,arms=z['x'],z['arms'];need(x.ndim==2 and x.shape[1]==2048 and len(x)>0 and arms.shape==(len(x),) and np.issubdtype(arms.dtype,np.integer) and np.all((arms>=0)&(arms<3)) and np.isfinite(x).all(),'HE_INPUT')
        expect=np.sum(x*p['weights'][arms],axis=1)+p['bias'][arms];got=np.asarray(r['values'],float);need(got.shape==expect.shape and np.isfinite(got).all() and np.isfinite(expect).all(),'HE_OUTPUT');err=abs(got-expect);need(np.all(np.sign(got)==np.sign(expect)) and np.all(err<=1e-4+1e-5*abs(expect)),'HE_DIFFERENTIAL');count+=len(got);maxerr=max(maxerr,float(err.max()))
    need(count==a['readouts']==world['modelCalls'] and a['raw_sign_changes']==a['outside_prior_numerical_tolerance']==0,'HE_COVERAGE')
    return dict(readouts=count,max_abs_error=maxerr,sign_changes=0)


def verify_evidence(report,base,pack):
    r=read(report);need(hashlib.sha256(json.dumps(r,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()==REPORT_SEMANTIC_SHA,'REPORT_IDENTITY');m=read(checked(pack/'manifest.json',PACK_SHA));P.verify_manifest(base);checked(base/'SHA256_MANIFEST.json',PARENT_MANIFEST_SHA)
    need(r['schema']==m['schema']=='nanojev.he12a.gameplay-residual.v1' and r['status']=='RESIDUAL_PACK_EVALUATED_RESEARCH_ONLY' and r['production_admitted'] is m['production_admitted'] is False,'REPORT_STATUS')
    need(r['pack']['manifest_sha256']==PACK_SHA and all(r['pack'][k]==v for k,v in m.items()) and r['binding']==m['binding'],'REPORT_PACK_BINDING')
    need(m['binding']['parent_pack_sha256'] is None and m['binding']['model_sha256']==P.MODEL_SHA and m['binding']['encoder_sha256']==P.ORIGINAL_SHA and m['binding']['release_sha256']==PARENT_MANIFEST_SHA and m['shared_all_arms'] is True,'PARENT_BINDING')
    need(m['files']=={'model.npz':MODEL_SHA,'residual.npz':RESIDUAL_SHA},'PACK_FILE_SET');checked(pack/'model.npz',MODEL_SHA);checked(pack/'residual.npz',RESIDUAL_SHA)
    P.check_arrays(pack/'model.npz',base/'source-candidate.npz');verify_fusion(base/'model.npz',pack/'model.npz',pack/'residual.npz')
    plan=r['plan'];need(plan['train_seeds']==TRAIN and plan['test_seeds']==TEST and plan['train_turns']==8 and plan['turns']==6 and plan['horizon']==2 and plan['skip_he'] is plan['skip_native'] is False,'EXPERIMENT_PLAN')
    # Verify actual fit inputs. used_seeds is an exclusion ledger, not the fit seed list.
    counts=[];xs=[];ys=[]
    need([s['seed'] for s in m['training']['shards']]==TRAIN and [s['seed'] for s in r['training']]==TRAIN,'TRAINING_SEED_ISOLATION')
    for s,t in zip(m['training']['shards'],r['training']):
        folder=report.parent/f"worker-{s['seed']}";sh=read(checked(folder/'shard.json',s['sha256']));need(sh['seed']==s['seed'] and sh['binding']==m['binding'] and sh['count']==s['count']==t['labels'],'SHARD_BINDING')
        z=arrays(checked(folder/'observations.npz',sh['observations_sha256']));checked(folder/'clear'/'experience.jsonl',sh['experience_sha256']);need(z['x'].shape==(s['count'],2048) and z['y'].shape==(s['count'],) and np.isfinite(z['x']).all() and np.isfinite(z['y']).all(),'SHARD_SHAPE');counts.append(s['count']);xs.append(z['x']);ys.append(z['y'])
    need(sum(counts)==m['training']['labels']==102,'LABEL_COUNT')
    x,y=np.concatenate(xs),np.concatenate(ys);d=arrays(pack/'residual.npz')['delta'];scale=np.maximum(np.sqrt(np.mean(x*x,axis=0)),1e-6);z=x/scale;ridge=m['training']['ridge'];need(ridge==100.,'RIDGE');refit=(z.T@np.linalg.solve(z@z.T+ridge*np.eye(len(z)),y))/scale
    need(np.allclose(refit,d,rtol=1e-7,atol=1e-8),'FIT_RECONSTRUCTION');need(math.isclose(float(np.mean(abs(x@d-y))),m['training']['fit_mae'],rel_tol=1e-8,abs_tol=1e-8),'FIT_MAE')
    need([e['seed'] for e in r['evaluation']]==TEST,'EVALUATION_SEEDS');rows=[];audits={}
    for e in r['evaluation']:
        w=e['worlds'];b,t,n=[w[k] for k in ('baseline','trained','native')];need(t['strategic_value']>max(b['strategic_value'],n['strategic_value']) and t['capitalLossCheckpoints']<=b['capitalLossCheckpoints'],'STRATEGIC_RESULT');row={'seed':e['seed'],'strategic_utility':{k:v['strategic_value'] for k,v in w.items()},'timing_ms_per_readout':{k:1000*v['inferenceSeconds']/v['modelCalls'] for k,v in w.items()},'final_metrics':{k:v['strategic_metrics'] for k,v in w.items()}}
        if e['seed']==TEST[0]:
            for label,mp in [('baseline',base/'model.npz'),('trained',pack/'model.npz')]:
                key=label+'-he';c=e['comparisons'][key];need(c['actionDifferences']==0 and c['maxTrajectoryDistance']==0 and c['finalDistance']==0 and w[key]['strategic_value']==w[label]['strategic_value'],'HE_BEHAVIOR');audits[key]=audit_he(report.parent/f"eval-{e['seed']}"/(key+'-engine'),mp,w[key])
        rows.append(row)
    need(audits['trained-he']['readouts']==4644 and audits['baseline-he']['readouts']==4752,'HE_EXPECTED_COVERAGE')
    parent=read(base/'release.json')
    return dict(schema='nanojev.he-affine-residual.release.v1',repo_id=REPO,tag=TAG,research_only=True,production_admitted=False,model_sha256=MODEL_SHA,residual_sha256=RESIDUAL_SHA,source_candidate_sha256=P.ORIGINAL_SHA,source_candidate=parent['source_candidate'],base_model=parent['base_model'],feature_contract=parent['feature_contract'],profile=parent['profile'],donor_sha256=parent['donor_sha256'],parent=dict(repo_id=P.REPO,tag=P.TAG,model_sha256=P.MODEL_SHA,manifest_sha256=PARENT_MANIFEST_SHA),training=dict(seeds=TRAIN,labels=102,rounds=32,horizon=2,objective=m['objective'],weights=r['objective_weights'],fit_mae=m['training']['fit_mae'],zero_residual_mae=m['training']['zero_residual_mae'],shard_receipts=m['training']['shards'],fit_reconstructed=True),evaluation=dict(seeds=TEST,rounds=6,worlds=rows,he_audits=audits,he_seed=TEST[0],he_action_differences=0,he_max_trajectory_distance=0,coefficients=6147,secret_depth=0,ct_ct=0),report_sha256=sha(report),residual_manifest_sha256=PACK_SHA,limitations=r['limits']+['Two evaluation seeds; encrypted gameplay on only the first; no broad generalization or production claim','used_seeds in original pack includes reserved evaluation seeds for future exclusion; fit inputs independently verified from the four training shards'])


def verify_payload(folder):
    m=read(folder/'SHA256_MANIFEST.json');need(set(m['files'])==set(FILES),'MANIFEST_FILES')
    for k,v in m['files'].items():checked(folder/k,v)
    for k,v in {'model.npz':MODEL_SHA,'residual.npz':RESIDUAL_SHA,'residual-manifest.json':PACK_SHA,'base-model.npz':P.MODEL_SHA,'source-candidate.npz':P.ORIGINAL_SHA}.items():need(m['files'][k]==v,'FROZEN_ARTIFACT:'+k)
    return m


def card(meta):
    return '''---
license: apache-2.0
base_model: Qwen/Qwen3-0.6B
tags:
- nanojev
- homomorphic-encryption
- ckks
- decision-scoring
- research
---
# NanoJev-HE-Affine-Residual — NJHE12A

By John R. Raymond

Gameplay-trained residual over the frozen [NJHE10J2 affine model](https://huggingface.co/johnrraymond/NanoJev-HE-Affine). Specialized strategic decision scoring, not a general language model. A shared affine correction is fused into all three arms; existing directional contrasts are preserved. No new online neural layers or secret multiplications. The public Qwen token embedding and projection remain necessary.

Four eight-round training campaigns supplied 102 counterfactual action comparisons, labeled by native game outcomes under a fixed continuation policy, not Qwen imitation. Two six-round evaluation campaigns had higher declared strategic utility than both the original affine and native Qwen. These are preliminary results, not a general intelligence or production qualification claim.

| Metric | Original affine | Trained affine | Native Qwen |
|---|---:|---:|---:|
| Utility, seed 62029120 | -1.4886 | -0.1301 | -0.4954 |
| Utility, seed 62029121 | -3.6254 | -3.4796 | -4.0868 |
| Inference ms/readout, matched encrypted seed (Qwen unencrypted) | 106.17 | 117.39 | 75.19 |

Live encrypted trained scoring: 4,644 readouts, zero clear fallbacks, zero action or trajectory differences from clear trained scoring, zero numerical sign changes, maximum error approximately 2.38e-8. Encryption timing is amortized per logical scoring readout, not standalone request latency. HE gameplay was evaluated on one seed only. The 10.6% observed slowdown relative to original encrypted affine is not established as intrinsic overhead; both use 6,147 scoring coefficients and the same affine circuit. The local HE worker colocates keys; this is not distributed privacy certification.

## Files and use

`model.npz` is the exact trained consolidated model. `residual.npz` is the learned shared correction; `residual-manifest.json` is the original pack manifest. `base-model.npz` and `source-candidate.npz` preserve the parent coefficients and feature projection. `release.json` contains provenance and sanitized evaluation evidence. `SHA256_MANIFEST.json` binds all payload files. Original `inference.py`, `rewrite.py`, `directional.py` and `live_he.py` are included unchanged from the verified parent release.

Download the pinned release tag, review the local code, and use the parent release's feature encoding and OpenFHE worker contract. `inference.Model(folder)` loads the consolidated model and verifies payload hashes. The explicit clear path is for comparison; `live_he.py` evaluates the same weights with CKKS in a compatible OpenFHE environment. No pickle or remote-code execution is required. See the parent release for the exact worker protocol. No raw gameplay data, keys, prompts, or machine-specific logs are published.

Research-only release. The parent affine and CLEF models remain unchanged.
'''


def export(report,base,output):
    pack=report.parent/'residual-pack';meta=verify_evidence(report,base,pack)
    if output.exists():
        verify_payload(output);need(read(output/'release.json')==meta,'EXISTING_RELEASE_DRIFT');return output
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent,prefix='residual-stage-') as tmp:
        stage=Path(tmp)/'payload';stage.mkdir()
        for name in ('model.npz','residual.npz'):shutil.copyfile(pack/name,stage/name)
        shutil.copyfile(pack/'manifest.json',stage/'residual-manifest.json');shutil.copyfile(base/'model.npz',stage/'base-model.npz')
        for name in ('source-candidate.npz','LICENSE','inference.py','rewrite.py','directional.py','live_he.py'):shutil.copyfile(base/name,stage/name)
        write(stage/'release.json',meta);(stage/'README.md').write_text(card(meta),encoding='utf-8');write(stage/'SHA256_MANIFEST.json',dict(schema='nanojev.he-affine-residual.sha256.v1',files={k:sha(stage/k) for k in FILES}));verify_payload(stage)
        subprocess.run([sys.executable,'-B','-c',"from inference import Model; import numpy as np; m=Model('.'); assert all(np.isfinite(m.score_features(np.zeros(2048),a)) for a in ('neutral','plus','minus'))"],cwd=stage,check=True,timeout=60);stage.rename(output)
    return output


def publish(folder,api,download):
    verify_payload(folder);names=set(FILES)|{'SHA256_MANIFEST.json'}
    api.create_repo(REPO,repo_type='model',private=False,exist_ok=True);info=api.model_info(REPO);need(info.private is False,'DESTINATION_NOT_PUBLIC');old=info.sha
    def remote_check(revision):
        need(set(api.list_repo_files(REPO,repo_type='model',revision=revision))-{'.gitattributes'}==names,'REMOTE_FILE_SET')
        for name in sorted(names):checked(download(REPO,name,repo_type='model',revision=revision),sha(folder/name))
    if set(api.list_repo_files(REPO,repo_type='model',revision=old))-{'.gitattributes'}:remote_check(old);commit=old
    else:commit=api.upload_folder(repo_id=REPO,repo_type='model',folder_path=str(folder),allow_patterns=sorted(names),commit_message='Publish frozen NJHE12A gameplay-trained affine research release',parent_commit=old).oid;remote_check(commit)
    api.create_tag(REPO,tag=TAG,revision=commit,repo_type='model',exist_ok=True);need(api.model_info(REPO,revision=TAG).sha==commit,'IMMUTABLE_TAG_CONFLICT');remote_check(commit)
    return dict(repo_id=REPO,tag=TAG,commit=commit,manifest_sha256=sha(folder/'SHA256_MANIFEST.json'),remote_verified=True,url=f'https://huggingface.co/{REPO}/tree/{TAG}')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--report',type=Path,default=ROOT/'NJHE12A'/RUN/'report.json');p.add_argument('--base',type=Path,default=ROOT/'releases'/P.TAG/'payload');p.add_argument('--publish',action='store_true');a=p.parse_args(argv)
    root=ROOT/'releases'/TAG;folder=export(a.report.resolve(),a.base.resolve(),root/'payload');print('NJHE12A RELEASE VERIFIED',folder,flush=True)
    if a.publish:
        from huggingface_hub import HfApi,hf_hub_download
        result=publish(folder,HfApi(),hf_hub_download);write(root/'publication.json',result);print(result['url'],flush=True)
    else:print('LOCAL_EXPORT_ONLY; add --publish to upload',flush=True)
    return 0
if __name__=='__main__':raise SystemExit(main())
