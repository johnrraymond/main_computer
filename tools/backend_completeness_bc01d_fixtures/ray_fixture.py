import sys, socket, ray
mode,nonce=sys.argv[1:]
# A driver outside the cluster must use Ray Client, not the GCS bootstrap address.
ray.init(address='ray://head:10001',namespace='bc',logging_level='ERROR')
@ray.remote
def calc(v): return v*7,socket.gethostname()
@ray.remote(num_cpus=0)
class Counter:
    def __init__(self,v): self.v=v
    def read(self): return self.v,socket.gethostname()
try:
    if mode=='task': assert ray.get(calc.remote(6),timeout=20)==(42,'head'), 'RAY_REMOTE_RESULT'
    elif mode=='create':
        a=Counter.options(name='bc-'+nonce,lifetime='detached').remote(nonce)
        assert ray.get(a.read.remote(),timeout=60)==(nonce,'head'), 'RAY_NAMED_ACTOR_RESULT'
    elif mode=='read': assert ray.get(ray.get_actor('bc-'+nonce).read.remote(),timeout=60)==(nonce,'head'), 'RAY_INDEPENDENT_ACTOR_RESULT'
    else: raise AssertionError('unknown mode')
finally: ray.shutdown()
print('BC01D_PASS')
