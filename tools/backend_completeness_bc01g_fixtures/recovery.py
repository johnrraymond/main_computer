"""Artifact bytes are read from the actual filer and restored from a new volume."""
import hashlib, pathlib, sys, urllib.request, urllib.error, json
mode,nonce=sys.argv[1:3]
url='http://sea:8888/bc/'+nonce+'.bin'
expected=(b'BC\x00\xff'+nonce.encode()+bytes(range(256)))*17

def fetch():
    with urllib.request.urlopen(url,timeout=15) as r: return r.read()

def put(data):
    with urllib.request.urlopen(urllib.request.Request(url,data=data,method='PUT',headers={'Content-Type':'application/octet-stream'}),timeout=15) as r: assert r.status in (200,201,204)

def verify(data):
    assert data==expected, 'COMP07_BYTES_MISMATCH'
    return hashlib.sha256(data).hexdigest()

if mode=='ready':
    with urllib.request.urlopen('http://sea:8888/?pretty=y',timeout=15) as r: assert r.status==200
elif mode=='write': put(expected); print(verify(fetch()))
elif mode=='stage':
    data=fetch(); digest=verify(data); assert digest==sys.argv[3]
    p=pathlib.Path('/work'); (p/'artifact.bin').write_bytes(data); (p/'metadata.sql').write_text(sys.argv[4],encoding='utf-8')
    (p/'manifest.json').write_text(json.dumps({'id':nonce,'sha256':digest,'bytes':len(data)}),encoding='utf-8')
elif mode=='delete':
    with urllib.request.urlopen(urllib.request.Request(url,method='DELETE'),timeout=15) as r: assert r.status in (200,202,204)
    try: fetch()
    except urllib.error.HTTPError as e: assert e.code==404
    else: raise AssertionError('COMP07_SOURCE_NOT_DESTROYED')
elif mode=='rehydrate':
    p=pathlib.Path('/restore/work'); data=(p/'artifact.bin').read_bytes(); digest=verify(data)
    assert json.loads((p/'manifest.json').read_text())=={'id':nonce,'sha256':digest,'bytes':len(data)}
    put(data); assert verify(fetch())==digest
    print((p/'metadata.sql').read_text(encoding='utf-8'))
elif mode=='read': print(verify(fetch()))
else: raise ValueError('unknown mode')
