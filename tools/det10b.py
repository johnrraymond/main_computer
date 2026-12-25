"""DET10B three-eyes core: algebra, tail surprise, evidence, accumulators."""
import bisect, math, random

def three_eyes(l_ref,l_batch,l_claim):
    return {"U_I":-l_ref,"U_N":l_batch-l_ref,"U_C":l_claim-l_ref,
            "D":l_claim-l_batch}
def tail_surprise(d,honest_abs):
    # finite-sample calibrated tail with +1 smoothing, ties included
    k=len(honest_abs)-bisect.bisect_left(honest_abs,abs(d))
    q=(k+1)/(len(honest_abs)+1)
    return -math.log(q),q
def llr_increment(p_counterfeit,p_honest):
    return math.log(p_counterfeit/p_honest)
class Evidence:
    def __init__(self,boundary=math.log(99)):
        self.value=0.0;self.boundary=boundary;self.crossed=False
    def update(self,inc):
        self.value+=inc
        if self.value>=self.boundary: self.crossed=True
        return self.value/self.boundary
class Accumulator:
    def __init__(self,mode="raw",expected=1.0):
        self.mode=mode;self.expected=expected;self.value=0.0
    def update(self,s):
        if self.mode=="raw": self.value+=s
        else: self.value=max(0.0,self.value+s-self.expected)
        return self.value
    def reset(self): self.value=0.0
def kl(p,q):
    return sum(pi*math.log(pi/qi) for pi,qi in zip(p,q) if pi>0)
def dual_enlightenment(prior_h,post_h,prior_theta_given_h,post_theta_given_h):
    k_auth=kl(post_h,prior_h)
    k_under=sum(post_h[i]*kl(post_theta_given_h[i],prior_theta_given_h[i])
                for i in range(len(post_h)))
    return k_auth,k_under,k_auth+k_under
def mixture_select(locations,surprises,epsilon,rng):
    if rng.random()<epsilon:
        return rng.choice(locations),"random"
    return locations[max(range(len(locations)),key=lambda i:surprises[i])],"surprise"

def surprise_bits(q):
    return -math.log2(q)
def binary_entropy(p):
    if p in (0,1): return 0.0
    return -p*math.log2(p)-(1-p)*math.log2(1-p)
def predictive_improvement_bits(q1,q0):
    return math.log2(q1/q0)
def mean_predictive_improvement(pairs):
    return sum(predictive_improvement_bits(a,b) for a,b in pairs)/len(pairs)
