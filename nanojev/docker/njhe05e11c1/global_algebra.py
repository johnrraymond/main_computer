"""One shared public lowering for the metadata planner and the live backend.
No value-dependent refresh decisions. All explicit sites are bounded inputs,
normalized coordinates or powers of normalized coordinates.
"""

class GlobalAlgebra:
    def at(self, site, x):
        if site in self.choice.get('sites', ()):
            return self.ready(x, 17)
        return x

    def estrin(self,x,spec):
        if self.active=='exp_mask': x=self.at('entry',x)
        lo,hi=spec['lo'],spec['hi']; scale=2/(hi-lo); shift=-(lo+hi)/(hi-lo)
        t=x if scale==1. else self.scale(x,scale)
        if shift: t=self.shift(t,shift)
        t=self.at('coordinate',t)
        c=spec['coefficients']; powers={1:t}
        def power(n):
            if n not in powers:
                z=self.mul(power(n//2),power(n//2))
                powers[n]=self.at('power'+str(n),z)
            return powers[n]
        def rec(cs):
            if len(cs)==1: return self.shift(self.scale(t,0.),float(cs[0]))
            if len(cs)==2: return self.shift(self.scale(t,float(cs[1])),float(cs[0]))
            split=1 << ((len(cs)-1).bit_length()-1)
            tail=cs[split:]; z=power(split)
            hi=self.scale(z,float(tail[0])) if len(tail)==1 else self.mul(z,rec(tail))
            return self.add(rec(cs[:split]),hi)
        return rec(c)

    def fast_normalize(self,x,spec,square):
        x=self.at('entry',x)
        if square: x=self.at('squared',self.mul(x,x))
        if self.choice.get('fused',False):
            lo,hi=spec['lo'],spec['hi']
            t=self.scaled_stride_sum(x,16,4,2/(hi-lo))
            t=self.shift(t,-(lo+hi)/(hi-lo))
            inv=self.estrin(t,dict(spec,lo=-1.,hi=1.))
        else:
            inv=self.estrin(self.stride_sum(x,16,4),spec)
        return self.mul(x,inv)
