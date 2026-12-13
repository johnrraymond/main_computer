"""Exact SC26A ingress wire accounting. No home-grown crypto or HE claims."""
from __future__ import annotations
import math, os, struct, time, zlib
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

RING=65536; SLOTS=RING//2; HIDDEN=1024; LIMB_BITS=28; VOCAB=151936
LIMIT=10; TOKEN_BITS=(VOCAB-1).bit_length()
# Explicit binary reference framing, not a deployed protocol: session, sequence,
# format, nonce, AES-GCM tag. Arm mask and two labels are encrypted with payload.
HEADER=struct.Struct('>16sQB'); META=struct.Struct('>IBII')


def need(ok,msg):
    if not ok:raise ValueError(msg)


def pack_ids(ids):
    out=bytearray(); acc=bits=0
    for v in ids:
        need(type(v) is int and 0<=v<VOCAB,'TOKEN_ID_RANGE')
        acc=(acc<<TOKEN_BITS)|v;bits+=TOKEN_BITS
        while bits>=8:
            bits-=8;out.append(acc>>bits);acc&=(1<<bits)-1
    if bits:out.append(acc<<(8-bits))
    return bytes(out)


def unpack_ids(data,n):
    need(len(data)==math.ceil(n*TOKEN_BITS/8),'TOKEN_WIRE_LENGTH')
    out=[];acc=bits=0
    for v in data:
        acc=(acc<<8)|v;bits+=8
        while bits>=TOKEN_BITS and len(out)<n:
            bits-=TOKEN_BITS;out.append(acc>>bits);acc&=(1<<bits)-1
    need(len(out)==n and acc==0 and all(v<VOCAB for v in out),'TOKEN_WIRE_DECODE')
    return out


def direct_sizes(n,limbs):
    # Fixed ring, arbitrary dense embedding layout is optimistic; complex-slot
    # dual packing not assumed. No actual serialization or security admission.
    groups=math.ceil(n*HIDDEN/SLOTS)
    raw=groups*2*RING*4*limbs
    packed=groups*2*math.ceil(RING*LIMB_BITS*limbs/8)
    # Seeded symmetric RLWE can omit one uniform polynomial if supported.
    # This is a favorable representation model, NOT an entropy lower bound or
    # actual Cerium supported seeded serialization.
    seeded=groups*(math.ceil(RING*LIMB_BITS*limbs/8)+32)
    return dict(limbs=limbs,dense_embedding_ciphertexts=groups,raw_uint32_bytes=raw,packed_two_polynomial_bytes=packed,seeded_one_polynomial_bytes=seeded,
        token_id_only_seeded_bytes=math.ceil(n/SLOTS)*(math.ceil(RING*LIMB_BITS*limbs/8)+32),status='REPRESENTATION_ESTIMATE_NOT_SERIALIZED')


class Control:
    """AEAD only at requester, used to measure a compact wire envelope.
    Worker cannot use this ciphertext as HE input. No worker key/decrypt API.
    """
    def __init__(self):
        self.aead=AESGCM(AESGCM.generate_key(bit_length=256));self.session=os.urandom(16);self.seq=0
    def roundtrip(self,payload,kind):
        self.seq+=1;header=HEADER.pack(self.session,self.seq,kind);nonce=os.urandom(12)
        t=time.perf_counter();wire=header+nonce+self.aead.encrypt(nonce,payload,header);enc=time.perf_counter()-t
        t=time.perf_counter();plain=self.aead.decrypt(wire[HEADER.size:HEADER.size+12],wire[HEADER.size+12:],wire[:HEADER.size]);dec=time.perf_counter()-t
        need(plain==payload,'CONTROL_ROUNDTRIP')
        return plain,dict(bytes=len(wire),encrypt_seconds=enc,decrypt_seconds=dec)


def measure(control,prompt,ids,labels,levels,logits):
    raw=prompt.encode('utf-8');need(bool(raw) and bool(ids),'EMPTY_REQUEST');need(len(labels)==2 and len(levels)==len(logits) and bool(levels),'OUTPUT_ABI')
    need(len(set(levels))==len(levels) and set(levels)<={-1,0,1},'ARM_ABI')
    budget=LIMIT*len(raw);mask=sum(1<<(v+1) for v in levels)
    # Canonical order matches response; both labels and levels stay private in this control.
    ordered=sorted(zip(levels,logits));response=struct.pack('>B',mask)+b''.join(struct.pack('>dd',*z) for _,z in ordered)
    _,out=control.roundtrip(response,255)
    meta=META.pack(len(ids),mask,*labels);packed=pack_ids(ids);need(unpack_ids(packed,len(ids))==ids,'TOKEN_ROUNDTRIP')
    candidates={}
    for kind,(name,data,restore) in enumerate([
        ('utf8',raw,lambda x:x),('utf8_deflate',zlib.compress(raw),zlib.decompress),
        ('token18',packed,lambda x:unpack_ids(x,len(ids))),('token18_deflate',zlib.compress(packed),lambda x:unpack_ids(zlib.decompress(x),len(ids)))],1):
        plain,m=control.roundtrip(meta+data,kind);need(plain[:META.size]==meta,'METADATA_ROUNDTRIP')
        need(restore(plain[META.size:])==(raw if name.startswith('utf8') else ids),'PAYLOAD_ROUNDTRIP')
        total=m['bytes']+out['bytes'];candidates[name]=dict(request_bytes=m['bytes'],response_bytes=out['bytes'],total_bytes=total,ratio=total/len(raw),within_budget=total<=budget,request_encrypt_seconds=m['encrypt_seconds'],requester_roundtrip_decrypt_seconds=m['decrypt_seconds'],response_encrypt_seconds=out['encrypt_seconds'],response_decrypt_seconds=out['decrypt_seconds'],status='AEAD_CONTROL_ONLY_NOT_PRIVATE_INFERENCE')
    direct={str(l):direct_sizes(len(ids),l) for l in (1,4,12,33,64)}
    for d in direct.values():
        d['seeded_embedding_ingress_within_budget']=d['seeded_one_polynomial_bytes']<=budget
        d['seeded_token_ingress_within_budget']=d['token_id_only_seeded_bytes']<=budget
    return dict(plaintext_utf8_bytes=len(raw),tokens=len(ids),arms=len(levels),budget_bytes=budget,control=candidates,direct=direct)
