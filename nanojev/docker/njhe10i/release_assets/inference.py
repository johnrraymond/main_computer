"""Standalone client for the frozen NJHE10J2 affine scorer.
No transformer forward and no remote-code loading. Clear scoring is explicit;
use live_he.py for encrypted scoring with the same coefficients.
"""
from __future__ import annotations
import hashlib,json
from pathlib import Path
import numpy as np
from rewrite import encode_tokens
from directional import validate,score,ARMS


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def load_npz(path):
    with np.load(path,allow_pickle=False) as z:return {k:z[k] for k in z.files}


def load_release(folder):
    folder=Path(folder); manifest=json.loads((folder/'SHA256_MANIFEST.json').read_text(encoding='utf-8'))
    for name,digest in manifest['files'].items():
        if Path(name).name!=name or sha(folder/name)!=digest:raise ValueError('RELEASE_HASH:'+name)
    meta=json.loads((folder/'release.json').read_text(encoding='utf-8'))
    p=load_npz(folder/'model.npz');validate(p)
    original=load_npz(folder/'source-candidate.npz')
    if p['weights'].shape!=(3,2048) or len(p['q']) or original['basis'].shape!=(1024,128) or int(original['bins'])!=16:raise ValueError('AFFINE_SHAPE')
    return meta,p,original


def encode_choice(tok,question):
    # Exact native SC24 choice-token contract used in J2.
    prefix=tok.apply_chat_template([{'role':'user','content':question}],tokenize=False,add_generation_prompt=True,enable_thinking=False)+'Choice:'
    def ids(s):return list(tok(s,add_special_tokens=False)['input_ids'])
    base=ids(prefix);tokens=[]
    for label in (' A',' B'):
        full=ids(prefix+label)
        if full[:-1]!=base or len(full)!=len(base)+1:raise ValueError('CHOICE_TOKEN_BOUNDARY_NOT_SINGLE_TOKEN')
        token=full[-1]
        if token in tok.all_special_ids or tok.decode([token],clean_up_tokenization_spaces=False).strip()!=label.strip():raise ValueError('INVALID_CHOICE_TOKEN')
        tokens.append(token)
    if tokens[0]==tokens[1]:raise ValueError('CHOICE_LABEL_COLLISION')
    return base,tokens


class Model:
    def __init__(self,folder,local_files_only=True):
        self.meta,self.params,self.original=load_release(folder)
        self.local_files_only=local_files_only;self.tok=None;self.weight=None
    def _load_embedding(self):
        if self.weight is not None:return
        import torch
        from huggingface_hub import hf_hub_download
        from transformers import AutoTokenizer
        from safetensors import safe_open
        src=self.meta['base_model'];files={**src['checkpoint_files'],**src['tokenizer_files']};paths={}
        for name,digest in files.items():
            if Path(name).name!=name:raise ValueError('BASE_FILE_NAME')
            path=Path(hf_hub_download(src['model'],name,revision=src['revision'],local_files_only=self.local_files_only))
            if sha(path)!=digest:raise ValueError('BASE_FILE_HASH:'+name)
            paths[name]=path
        self.tok=AutoTokenizer.from_pretrained(str(paths['tokenizer.json'].parent),local_files_only=True,trust_remote_code=False)
        for name in src['checkpoint_files']:
            with safe_open(str(paths[name]),framework='pt',device='cpu') as f:
                if 'model.embed_tokens.weight' in f.keys():
                    if self.weight is not None:raise ValueError('DUPLICATE_EMBEDDING')
                    self.weight=f.get_tensor('model.embed_tokens.weight')
        if self.weight is None or self.weight.ndim!=2 or self.weight.shape[1]!=1024:raise ValueError('EMBEDDING_SHAPE')
    def features(self,question):
        import torch
        self._load_embedding();ids,_=encode_choice(self.tok,question)
        if not 0<len(ids)<=32768:raise ValueError('PROMPT_LENGTH')
        x=self.weight[torch.tensor(ids,dtype=torch.long)].half().float().numpy()
        return encode_tokens(x,self.original['basis'],int(self.original['bins'])).reshape(-1)
    def score_features(self,x,arm='neutral'):
        x=np.asarray(x,dtype=float).reshape(1,-1)
        return float(score(x,np.array([ARMS.index(arm)]),self.params)[0])
    def clear(self,question,arm='neutral'):
        return self.score_features(self.features(question),arm)
