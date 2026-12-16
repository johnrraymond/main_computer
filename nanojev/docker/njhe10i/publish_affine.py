"""Publish only the exact NJHE10J2 game-tested affine research release.
No training, game changes, CLEF champion changes, or raw report uploads.
"""
from __future__ import annotations
import argparse,hashlib,json,shutil,sys,tempfile
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]/'runtime'/'reports'/'nanojev-he'
REPO='johnrraymond/NanoJev-HE-Affine'
TAG='njhe10j2-affine-20261215'
RUN='run-20261215T215306Z-d91d26d7'
SOURCE_RUN='run-20261215T194537Z-2a115883'
SOURCE_ID='spectral-16-128-prefix-group-rollout-4-26'
ORIGINAL_SHA='0934d4fc6bedd0f58fee45555c385ecaaa10b9105154cd731894795ee7d3dd7d'
MODEL_SHA='3ca420c6656989b56bb848e7306434c727a8722b31dd5f73016cc3eb64ab041e'
SOURCE_REPORT_SHA='fee0d15560a578445798408b1b2a70e96e94535d5ebf2cb5ed7a9aef948a6d46'
FILES=('model.npz','source-candidate.npz','release.json','README.md','LICENSE','inference.py','rewrite.py','directional.py','live_he.py')


def need(ok,why):
    if not ok:raise ValueError(why)


def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,o):Path(p).write_text(json.dumps(o,sort_keys=True,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def checked(p,digest):
    need(Path(p).is_file() and sha(p)==digest,'ARTIFACT_HASH:'+str(p));return Path(p)


def verify_evidence(r,s):
    need(r['schema']=='nanojev.he10j2.engine-bakeoff.v1' and r['status']=='BAKEOFF_COMPLETE_RESEARCH_ONLY' and r['production_admitted'] is False,'J2_STATUS')
    need(r['seeds']==[62028811] and r['calibration_seeds']==[62028810] and r['turns']==3 and r['requests_per_pair']==54 and r['profile']['name']=='fast-3','EXPERIMENT_IDENTITY')
    need(r['source_sha256']==SOURCE_REPORT_SHA and s['schema']=='nanojev.he10i.weight-rewrite.v1','SOURCE_REPORT_IDENTITY')
    c=next(c for c in r['candidates'] if c['name']=='candidate-0');need(c['source_id']==SOURCE_ID and c['source_artifact_sha256']==ORIGINAL_SHA and c['adapted_sha256']==MODEL_SHA and c['adapted_artifact']=='candidate-0.npz' and c['coefficients']==6147 and c['nonzero_quadratic_terms']==0 and c['benchmark_accuracy']==.8203125,'CANDIDATE_IDENTITY')
    need(c['benchmark_qualified'] is False,'BENCHMARK_STATUS');need(s['confirmation'][SOURCE_ID]['swap_corrected']['accuracy']==.8203125,'SOURCE_BENCHMARK')
    original=next(c for c in s['candidates'] if c['id']==SOURCE_ID);need(original['file']==SOURCE_ID+'.npz' and original['sha256']==ORIGINAL_SHA,'SOURCE_CANDIDATE')
    worlds={w['level']:w for w in r['runs'][0]['worlds']};native,clear,he=[worlds[k] for k in ('native','candidate-0-clear','candidate-0-encrypted')]
    comparisons=r['runs'][0]['comparisons'];trans=next(x for x in comparisons if x['control']=='native' and x['candidate']=='candidate-0-clear');enc=next(x for x in comparisons if x['control']=='candidate-0-clear' and x['candidate']=='candidate-0-encrypted')
    audit=he['he'];need(he['encryptedDuringGame'] and not he['pairedNeutralOnly'] and he['clearFallbacks']==0 and he['physicalBackboneForwards']==0,'LIVE_HE_CONTRACT')
    need(audit['readouts']==he['modelCalls']==clear['modelCalls']==2322 and audit['setup']['model_sha256']==MODEL_SHA and audit['raw_sign_changes']==0 and audit['outside_prior_numerical_tolerance']==0,'HE_AUDIT')
    need(enc['actionDifferences']==0 and enc['maxTrajectoryDistance']==0 and enc['matched_readouts']['shared']['count']==2322 and trans['actionDifferences']==1,'TRAJECTORY_EVIDENCE')
    src=s['source'];need(src['model']=='Qwen/Qwen3-0.6B' and src['revision']=='c1899de289a04d12100db370d81485cdf75e47ca' and src['device']=='cuda','BASE_MODEL')
    return {'schema':'nanojev.he-affine.release.v1','repo_id':REPO,'tag':TAG,'research_only':True,'production_admitted':False,'source_candidate':SOURCE_ID,'source_candidate_sha256':ORIGINAL_SHA,'model_sha256':MODEL_SHA,'source_report_sha256':SOURCE_REPORT_SHA,'base_model':{k:src[k] for k in ('model','revision','checkpoint_files','tokenizer_files')},'feature_contract':{'bins':16,'rank':128,'embedding_cast':'float16_then_float32','choice_suffix':'Choice:','arms':['neutral','plus','minus'],'output':'raw A-minus-B margin'},'profile':r['profile'],'donor_response':'calibrated approximation, not internal intervention','donor_sha256':r['donor_sha256'],'calibration_sha256':r['calibration_sha256'],'evaluation':{'seed':62028811,'calibration_seed':62028810,'rounds':3,'source_benchmark_accuracy_before_adaptation':c['benchmark_accuracy'],'source_benchmark_qualified':False,'adapted_benchmark_retested':False,'coefficients':6147,'public_projection_coefficients':131072,'encrypted_readouts':2322,'native_action_differences':trans['actionDifferences'],'encryption_action_differences':enc['actionDifferences'],'encryption_max_trajectory_distance':enc['maxTrajectoryDistance'],'native_directional_contrasts':trans['matched_readouts']['directional_contrasts'],'encrypted_directional_contrasts':enc['matched_readouts']['directional_contrasts'],'max_abs_encryption_error':audit['maximum_absolute_error'],'native_seconds':native['seconds'],'clear_seconds':clear['seconds'],'encrypted_seconds':he['seconds'],'encrypted_vs_native_ratio':he['seconds']/native['seconds'],'encrypted_vs_clear_ratio':he['seconds']/clear['seconds']}}


def check_arrays(model,original):
    with np.load(model,allow_pickle=False) as z:
        need(set(z.files)=={'weights','bias','u','q','powers'},'MODEL_KEYS');need(z['weights'].shape==(3,2048) and z['bias'].shape==(3,) and z['u'].shape==(0,2048) and z['q'].shape==z['powers'].shape==(0,) and all(np.isfinite(z[k]).all() for k in z.files),'MODEL_SHAPES')
    with np.load(original,allow_pickle=False) as z:
        need(z['basis'].shape==(1024,128) and int(z['bins'])==16 and np.isfinite(z['basis']).all(),'ENCODER_SHAPE')


def verify_manifest(folder):
    m=read(folder/'SHA256_MANIFEST.json');need(set(m['files'])==set(FILES),'MANIFEST_FILES')
    for name,d in m['files'].items():checked(folder/name,d)
    need(m['files']['model.npz']==MODEL_SHA and m['files']['source-candidate.npz']==ORIGINAL_SHA,'MANIFEST_MODEL');return m


def audit_requests(folder,model):
    # Recheck all actual encrypted replies against frozen release bytes; never publish inputs.
    with np.load(model,allow_pickle=False) as z:w=z['weights'];b=z['bias']
    count=0;maxerr=0.
    for i in range(28):
        p=folder/f'{i:06}.npz';reply=read(folder/f'{i:06}.json');need(reply['status']=='PASS' and reply['sequence']==i and reply['input_sha256']==sha(p) and reply['model_sha256']==MODEL_SHA,'HE_RECEIPT_IDENTITY')
        with np.load(p,allow_pickle=False) as z:x=z['x'];arms=z['arms']
        need(x.ndim==2 and x.shape[1]==2048 and arms.shape==(len(x),) and np.all((arms>=0)&(arms<3)) and np.issubdtype(arms.dtype,np.integer),'HE_REQUEST_SHAPE')
        expected=np.sum(x*w[arms],axis=1)+b[arms];y=np.asarray(reply['values'],float);need(y.shape==expected.shape and np.isfinite(y).all() and np.isfinite(expected).all(),'HE_REPLY_SHAPE');err=abs(y-expected);need(np.all(np.sign(y)==np.sign(expected)) and np.all(err<=1e-4+1e-5*abs(expected)),'HE_RELEASE_DIFFERENTIAL');count+=len(y);maxerr=max(maxerr,float(err.max()))
    need(count==2322,'HE_RELEASE_COVERAGE');return {'readouts':count,'max_abs_error':maxerr,'sign_changes':0}


def export(report,source_report,output):
    import subprocess
    r=read(report);s=read(checked(source_report,SOURCE_REPORT_SHA));meta=verify_evidence(r,s);meta['game_report_sha256']=sha(report)
    model=checked(report.parent/'candidate-0.npz',MODEL_SHA);original=checked(source_report.parent/(SOURCE_ID+'.npz'),ORIGINAL_SHA);check_arrays(model,original)
    meta['independent_release_audit']=audit_requests(report.parent/'seed-62028811'/'candidate-0-he-engine',model)
    meta['code_sha256']={k:sha(checked(HERE/k,r['sources'][k])) for k in ('rewrite.py','directional.py','live_he.py')}
    if output.exists():
        verify_manifest(output);need(read(output/'release.json')==meta,'EXISTING_RELEASE_DRIFT');return output
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='affine-stage-',dir=output.parent) as tmp:
        stage=Path(tmp)/'payload';stage.mkdir();shutil.copyfile(model,stage/'model.npz');shutil.copyfile(original,stage/'source-candidate.npz')
        for name in ('README.md','LICENSE','inference.py'):shutil.copyfile(HERE/'release_assets'/name,stage/name)
        for name in ('rewrite.py','directional.py','live_he.py'):shutil.copyfile(HERE/name,stage/name)
        write(stage/'release.json',meta);write(stage/'SHA256_MANIFEST.json',{'schema':'nanojev.he-affine.sha256.v1','files':{name:sha(stage/name) for name in FILES}});verify_manifest(stage)
        # Test actual staged package, with no repository import paths and no network.
        subprocess.run([sys.executable,'-B','-c',"from inference import Model; import numpy as np; m=Model('.'); x=np.zeros(2048); assert all(np.isfinite(m.score_features(x,a)) for a in ('neutral','plus','minus'))"],cwd=stage,check=True,timeout=60)
        stage.rename(output)
    return output


def publish(folder,api,download):
    # Fixed destination; this code cannot update CLEF or its champion.
    verify_manifest(folder);names=set(FILES)|{'SHA256_MANIFEST.json'}
    api.create_repo(REPO,repo_type='model',private=False,exist_ok=True)
    info=api.model_info(REPO);need(info.private is False,'DESTINATION_NOT_PUBLIC');old=info.sha
    existing=set(api.list_repo_files(REPO,repo_type='model',revision=old))
    def remote_check(revision):
        remote=set(api.list_repo_files(REPO,repo_type='model',revision=revision));need(remote-{'.gitattributes'}==names,'REMOTE_FILE_SET')
        for name in sorted(names):checked(download(REPO,name,repo_type='model',revision=revision),sha(folder/name))
    if existing-{'.gitattributes'}:
        # Never overwrite a divergent model repo; retries only reuse exact payload.
        remote_check(old);commit=old
    else:
        result=api.upload_folder(repo_id=REPO,repo_type='model',folder_path=str(folder),allow_patterns=sorted(names),commit_message='Publish frozen NJHE10J2 affine research release',parent_commit=old);commit=result.oid;remote_check(commit)
    api.create_tag(REPO,tag=TAG,revision=commit,repo_type='model',exist_ok=True)
    need(api.model_info(REPO,revision=TAG).sha==commit,'IMMUTABLE_TAG_CONFLICT');remote_check(commit)
    return {'repo_id':REPO,'tag':TAG,'commit':commit,'manifest_sha256':sha(folder/'SHA256_MANIFEST.json'),'remote_verified':True,'url':'https://huggingface.co/'+REPO+'/tree/'+TAG}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--report',type=Path,default=ROOT/'NJHE10J2'/RUN/'report.json');p.add_argument('--source-report',type=Path,default=ROOT/'NJHE10I'/SOURCE_RUN/'report.json');p.add_argument('--publish',action='store_true');a=p.parse_args(argv)
    root=ROOT/'releases'/TAG;root.mkdir(parents=True,exist_ok=True);folder=export(a.report.resolve(),a.source_report.resolve(),root/'payload');print('NJHE RELEASE VERIFIED',folder,flush=True)
    if a.publish:
        from huggingface_hub import HfApi,hf_hub_download
        result=publish(folder,HfApi(),hf_hub_download);write(root/'publication.json',result);print(json.dumps(result,indent=2),flush=True)
    else:print('LOCAL_EXPORT_ONLY; add --publish to upload the verified release',flush=True)
    return 0
if __name__=='__main__':raise SystemExit(main())
