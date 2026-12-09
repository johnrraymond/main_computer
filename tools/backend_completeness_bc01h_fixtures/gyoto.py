import sys,math,numpy as np
from gyoto import core,std
mode=sys.argv[1]; r0=10. if mode!='second_parameter' else 20.; end=4.; metric=std.KerrBL(); metric.spin(0.); photon=core.Photon(); photon.setInitialCondition(metric,np.array([0.,r0,math.pi/2,0.,1/(1-2/r0),1.,0.,0.]),1); photon.xFill(end); n=photon.get_nelements()
assert n>=2,"GYOTO_SAMPLE_COUNT"
t=np.zeros(n);r=np.zeros(n);theta=np.zeros(n);phi=np.zeros(n); photon.getCoord(t,r,theta,phi)
assert np.all(np.isfinite(r)),"GYOTO_NONFINITE_RADIUS"
assert max(t)>=end,"GYOTO_TIME_RANGE"
assert r[-1]>r0,"GYOTO_RADIAL_DIRECTION"
expected=(r-r0)+2*np.log((r-2)/(r0-2))
assert np.max(np.abs(t-expected))<2e-4,"GYOTO_TIME_INVARIANT"
assert np.max(np.abs(theta-math.pi/2))<1e-6,"GYOTO_THETA_INVARIANT"
assert np.max(np.abs(phi))<1e-6,"GYOTO_PHI_INVARIANT"
print('BC01D_PASS')
