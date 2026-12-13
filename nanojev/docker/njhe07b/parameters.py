"""Pinned parameter inventory and deterministic representation checks.

Source: Cerium commit 6b487041f69bcd04fb2138b8be87635ddeb128d6,
benchmarks/bootstrap_32K/primes.py (Apache-2.0). These are public numbers,
not a security recommendation. The existing adapter indexes this table.
"""
import math
from functools import lru_cache
PRIMES=(204865537,205651969,206307329,207880193,209059841,210370561,211025921,211812353,214171649,215482369,215744513,216137729,216924161,217317377,218628097,219676673,220594177,221249537,222035969,222167041,222953473,223215617,224002049,224133121,225574913,228065281,228458497,228720641,230424577,230686721,230817793,231473153,232390657,232652801,234356737,235798529,236584961,236716033,239337473,239861761,240648193,241827841,244842497,244973569,245235713,245760001,246415361,249561089,253100033,253493249,254279681,256376833,256770049,257949697,258605057,260571137,260702209,261488641,261881857,263323649,263454721,264634369,265420801,268042241)
SOURCE='https://raw.githubusercontent.com/CMU-CAOS/Cerium/6b487041f69bcd04fb2138b8be87635ddeb128d6/benchmarks/bootstrap_32K/primes.py'

def is_prime(n):
    if n<2:return False
    if n%2==0:return n==2
    return all(n%d for d in range(3,math.isqrt(n)+1,2))

@lru_cache(maxsize=None)
def prime_inventory(n,bits):
    if n<=0 or n&(n-1) or not 2<=bits<=30:raise ValueError('RNS_INVENTORY_PARAMETERS')
    # NTT-compatible primes q == 1 mod 2N, with at most the specified bits.
    # This only counts candidates; it says nothing about security or backend support.
    step=2*n
    return tuple(q for q in range(step+1,1<<bits,step) if is_prime(q))

@lru_cache(maxsize=1)
def inventory():
    n=65536;bits=28;pool=prime_inventory(n,bits)
    if len(set(PRIMES))!=len(PRIMES) or not set(PRIMES)<=set(pool):raise ValueError('PINNED_PRIME_TABLE_INVALID')
    return dict(source=SOURCE,prime_count=len(PRIMES),prime_prefix=list(PRIMES[:12]),ring_dimension=n,limb_bits=bits,all_ntt_primes_at_most_28_bits=len(pool),all_ntt_primes_exactly_28_bits=sum(q.bit_length()==bits for q in pool),note='All primes are an upper bound on available data limbs; key-switch special primes and scale constraints can further reduce capacity.')

def parameter_check(level):
    i=inventory();fits=level<=i['prime_count'];fixed_pool=level<=i['all_ntt_primes_at_most_28_bits']
    return dict(fits_pinned_prime_count=fits,exact_pinned_data_modulus_bit_length=math.prod(PRIMES[:level]).bit_length() if fits else None,exact_pinned_log2_data_modulus=sum(math.log2(p) for p in PRIMES[:level]) if fits else None,possible_prime_count_at_same_ring_and_limb_width=fixed_pool,possible_prime_count_using_only_28_bit_primes=level<=i['all_ntt_primes_exactly_28_bits'],backend_status='COUNT_FITS_ONLY_NOT_SECURITY_ADMITTED' if fits else 'EXCEEDS_PINNED_PRIME_TABLE',note='Special primes, actual DSL limits, security and device allocations remain separate checks.')
