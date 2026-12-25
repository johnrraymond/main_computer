import math
def posterior(prior,likelihood):
    w={z:prior[z]*likelihood[z] for z in prior}; s=sum(w.values())
    return {z:w[z]/s for z in w}
def accounting(prior,post,z):
    total=-math.log2(prior[z]); obs=math.log2(post[z]/prior[z]); inv=-math.log2(post[z])
    return obs,inv,total
