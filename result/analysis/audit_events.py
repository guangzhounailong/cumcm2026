"""独立复算生产终点左右状态，并检查Q2热方程的离散平衡。"""
import numpy as np
from run_validation import HERE, q2, q3, q4, save, signature


def main():
    results={}
    old_t=np.full(81,28.)
    old_second=0.
    heat_storage=heat_flux=max_heat=0.
    min_c=float('inf')
    def observe(second,t,c,w,ambient):
        nonlocal old_t,old_second,heat_storage,heat_flux,max_heat,min_c
        # 在收敛状态重建所采用的rho*cp*dT项，不把它误作d(rho*cp*T)。
        capacity=q2.density(c)*q2.specific_heat(c)
        heat_storage+=float(w@(capacity*(t-old_t)))
        heat_flux+=(second-old_second)*25*.02*(ambient[0]-t[-1])
        max_heat=max(max_heat,abs(heat_storage-heat_flux)/(28*q2.density(2.55)*q2.specific_heat(2.55)*w.sum()))
        min_c=min(min_c,float(c.min()))
        old_t=t.copy(); old_second=second
    q2.solve_coupled(q2.load_environment(),observer=observe)
    results['Q2_heat_equation_balance_relative']=max_heat
    results['Q2_minimum_internal_moisture']=min_c
    original=q3.locate_finish
    def locate3(stepper,t,c,second,dt,env,means,tolerance,flux='harmonic'):
        out=original(stepper,t,c,second,dt,env,means,tolerance,flux)
        lo,hi=out[3]
        _,cl=stepper.advance(t,c,lo-second,q3.boundary(lo,env,means),flux=flux)
        results['Q3_event']={'left_max':float(cl.max()),'right_max':float(out[2].max()),'width_s':hi-lo,
                             'passes':bool(cl.max()>=.15 and out[2].max()<.15 and hi-lo<=tolerance)}
        return out
    try:
        q3.locate_finish=locate3
        q3.solve(progress=False)
    finally:
        q3.locate_finish=original
    original4=q4.locate_finish
    def locate4(stepper,t,c,second,dt,inputs,shrink,tolerance=.01):
        out=original4(stepper,t,c,second,dt,inputs,shrink,tolerance)
        lo,hi=out[3]
        _,cl=stepper.advance(t,c,lo-second,inputs.radius(lo,shrink),inputs.ambient(lo))
        results['Q4_event']={'left_max':float(cl.max()),'right_max':float(out[2].max()),'width_s':hi-lo,
                             'passes':bool(cl.max()>=.15 and out[2].max()<.15 and hi-lo<=tolerance)}
        return out
    try:
        q4.locate_finish=locate4
        q4.solve(progress=False)
    finally:
        q4.locate_finish=original4
    results['signature']=signature()
    save(HERE/'独立终点与热平衡.json',results)


if __name__=='__main__': main()
