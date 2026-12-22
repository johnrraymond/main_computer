"""NJLV20. Requester side, no model dependency. One pending request per object."""
from dataclasses import dataclass
from threading import Lock
import secrets
import struct
from cryptography.exceptions import InvalidSignature

EOS = (151643, 151645)
VOCAB = 151936
DOMAIN = b'NJLV20/v1/Qwen3-0.6B/fp32/greedy/eos-or-budget\0'

def pack_ids(ids, limit):
    if type(ids) is not tuple or not 1 <= len(ids) <= limit:
        raise ValueError('length')
    if any(type(i) is not int or not 0 <= i < VOCAB for i in ids):
        raise ValueError('token')
    return struct.pack('>H' + 'I'*len(ids), len(ids), *ids)

@dataclass(frozen=True)
class Request:
    nonce: bytes
    model: bytes
    prompt: tuple
    budget: int

    def wire(self):
        if any(type(x) is not bytes or len(x)!=32 for x in (self.nonce,self.model)):
            raise ValueError('identity')
        if type(self.budget) is not int or not 1 <= self.budget <= 128:
            raise ValueError('budget')
        return DOMAIN + self.nonce + self.model + bytes([self.budget]) + pack_ids(self.prompt,256)

    def message(self, tokens):
        body = self.wire() + pack_ids(tokens,self.budget)
        if any(i in EOS for i in tokens[:-1]) or (len(tokens)<self.budget and tokens[-1] not in EOS):
            raise ValueError('stop')
        return body

def issue(model,prompt,budget):
    req=Request(secrets.token_bytes(32),model,tuple(prompt),budget)
    req.wire()
    return req

class Pending:
    def __init__(self,req,generator,monitor):
        if generator.public_bytes_raw()==monitor.public_bytes_raw():
            raise ValueError('duplicate signer')
        req.wire()
        self.req,self.keys=req,(generator,monitor)
        self.lock=Lock()
        self.used=False

    def accept(self,packet):
        """Return the authenticated immutable IDs or None. Render only these IDs."""
        with self.lock:
            if self.used or type(packet) is not bytes or not 134 <= len(packet) <= 130+4*self.req.budget:
                return None
            n=int.from_bytes(packet[:2],'big')
            if len(packet)!=130+4*n:
                return None
            tokens=struct.unpack_from('>'+'I'*n,packet,2)
            try:
                msg=self.req.message(tokens)
                self.keys[0].verify(packet[-128:-64],b'G'+msg)
                self.keys[1].verify(packet[-64:],b'M'+msg)
            except (ValueError,InvalidSignature):
                return None
            self.used=True
            return tokens
