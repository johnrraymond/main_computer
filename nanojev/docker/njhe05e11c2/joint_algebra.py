"""Joint arithmetic and refresh choices. One lowering for model and GPU.
No secret-dependent control; retain the exact public Coarse3 polynomial.
"""

class JointAlgebra:
    def at(self,site,x):
        return self.ready(x,17) if site in self.choice.get('sites',()) else x

    def estrin(self,x,spec):
        if self.active=='exp_mask': x=self.at('entry',x)
        lo,hi=spec['lo'],spec['hi']; scale=2/(hi-lo); shift=-(lo+hi)/(hi-lo)
        t=x if scale==1. else self.scale(x,scale)
        if shift: t=self.shift(t,shift)
        t=self.at('coordinate',t); c=spec['coefficients']; powers={1:t}
        def power(n):
            if n not in powers:
                powers[n]=self.at('power'+str(n),self.mul(power(n//2),power(n-n//2)))
            return powers[n]
        def rec(cs):
            if len(cs)==1: return self.shift(self.scale(t,0.),float(cs[0]))
            if len(cs)==2: return self.shift(self.scale(t,float(cs[1])),float(cs[0]))
            split=1<<((len(cs)-1).bit_length()-1)
            tail=cs[split:]; z=power(split)
            hi=self.scale(z,float(tail[0])) if len(tail)==1 else self.mul(z,rec(tail))
            return self.add(rec(cs[:split]),hi)
        def sum_powers():
            vals=[self.scale(power(i),float(c[i])) for i in range(1,len(c)) if c[i]!=0]
            while len(vals)>1: vals=[self.add(vals[i],vals[i+1]) if i+1<len(vals) else vals[i] for i in range(0,len(vals),2)]
            return self.shift(vals[0],float(c[0]))
        def parity(cs,step=1):
            if len(cs)==1: return float(cs[0])
            if len(cs)==2: return self.shift(self.scale(power(step),float(cs[1])),float(cs[0]))
            ev=parity(cs[::2],step*2); od=parity(cs[1::2],step*2)
            y=self.scale(power(step),od) if isinstance(od,float) else self.mul(power(step),od)
            return self.shift(y,ev) if isinstance(ev,float) else self.add(ev,y)
        method=self.choice.get('eval','estrin')
        return rec(c) if method=='estrin' else sum_powers() if method=='powers' else parity(c)

    def fast_normalize(self,x,spec,square):
        x=self.at('entry',x)
        if square: x=self.at('squared',self.mul(x,x))
        if self.choice.get('basis')=='fused':
            lo,hi=spec['lo'],spec['hi']; t=self.scaled_stride_sum(x,16,4,2/(hi-lo)); t=self.shift(t,-(lo+hi)/(hi-lo))
            inv=self.estrin(t,dict(spec,lo=-1.,hi=1.))
        else:
            inv=self.estrin(self.at('denominator',self.stride_sum(x,16,4)),spec)
        return self.mul(self.at('numerator',x),self.at('inverse',inv))
