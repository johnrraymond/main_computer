import sys
import sympy as s
from einsteinpy.symbolic import MetricTensor,ChristoffelSymbols,RicciScalar
mode=sys.argv[1]
t,r,theta,phi=s.symbols('t r theta phi',real=True)
# c=G=1, signature (-,+,+,+), r>2M. Coordinate units are geometric.
def model(m,radius):
    if m<=0 or radius<=2*m: raise ValueError('outside fixture domain')
    f=1-2*m/r
    metric=MetricTensor(s.diag(-f,1/f,r*r,r*r*s.sin(theta)**2).tolist(),(t,r,theta,phi))
    gamma=ChristoffelSymbols.from_metric(metric).tensor()[1,0,0]
    expected=m*(1-2*m/r)/r**2
    assert s.simplify(gamma-expected)==0
    assert abs(float(gamma.subs(r,radius))-float(expected.subs(r,radius)))<1e-12
    return metric
if mode=='reference':
    met=model(s.Integer(1),s.Integer(8)); assert s.simplify(RicciScalar.from_metric(met).expr)==0
elif mode=='change': model(s.Integer(2),s.Integer(10))
elif mode=='invalid':
    try: model(s.Integer(2),s.Integer(3))
    except ValueError: pass
    else: raise AssertionError('fixture guard failed')
else: raise ValueError('mode')
print('BC01D_PASS')
