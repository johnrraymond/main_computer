"""Predeclared 3^8 screening design, not evidence of implemented techniques."""
from collections import Counter
from itertools import product, combinations

FACTORS = {
    'A': ('knowledge representation', ['confirmed observations', 'bounded estimates', 'probability distributions']),
    'B': ('destination selection', ['nearest feasible opportunity', 'economic and strategic valuation', 'expected value of information']),
    'C': ('survey intelligence', ['standard survey', 'objective-directed survey', 'adaptive information acquisition']),
    'D': ('navigation', ['shortest route', 'resource-constrained route', 'risk-adjusted route']),
    'E': ('colonization intelligence', ['immediate viability', 'economic break-even', 'long-term relative-power trajectory']),
    'F': ('institutional coordination', ['request and response', 'ranked institutional proposals', 'iterative coordinated planning']),
    'G': ('first contact', ['conservative protocol', 'Bayesian enemy-intent estimation', 'conditional minimax']),
    'H': ('captain autonomy', ['immediate personal preferences', 'multistage personal objectives', 'adaptive reprioritization']),
}
# Projective columns over GF(3). A×B and A×C each use two reserved
# two-degree-of-freedom columns; the four columns are NOT independent runs.
COLUMNS = dict(A=(1,0,0),B=(0,1,0),C=(0,0,1),D=(0,1,1),E=(0,1,2),F=(1,1,1),G=(1,1,2),H=(1,2,1),AB1=(1,1,0),AB2=(1,2,0),AC1=(1,0,1),AC2=(1,0,2),residual=(1,2,2))

def rows():
    return [dict(id=i, **{k:1+sum(a*b for a,b in zip(v,x))%3 for k,v in COLUMNS.items()}) for i,x in enumerate(product(range(3),repeat=3),1)]

def validate():
    rs=rows()
    assert len(rs)==27
    for k in COLUMNS: assert Counter(r[k] for r in rs)=={1:9,2:9,3:9}
    for a,b in combinations(COLUMNS,2):
        assert Counter((r[a],r[b]) for r in rs)=={x:3 for x in product(range(1,4),repeat=2)}
    return {'rows':27,'columns':13,'balancedPairs':78,'factorDegreesOfFreedom':16,'reservedInteractionDegreesOfFreedom':8,'remainingDegreesOfFreedom':2,'status':'DESIGN_VALIDATED'}

def design():
    return {'schema':'sc29.taguchi.design.v1','validation':validate(),'factors':FACTORS,'columns':COLUMNS,'rows':rows(), 'candidateImplementation':'NOT_IMPLEMENTED', 'executionAdmitted':False,'reservedInteractions':['A×B','A×C'],'aliasWarning':'Other interactions are aliased with main effects and reserved contrasts. Residual column is not pure error; replicate matched seeds and confirm on held-out worlds.', 'outerConditions':['geography','resources','starting position','foreign policy','information reliability','environmental danger'], 'controls':['fixed laws per matched seed','rotate focal civilization','fixed opposing configurations','matched random streams where applicable','mathematics first','unchanged established-scenario regression'], 'measurements':['verified useful discoveries','time and fuel','sustainable productive capacity','relative power','regime security','catastrophic losses','individual objectives','coordination','forecast calibration','compute cost'], 'confirmation':'Independent seeds; compare selected combination against control and predicted main effects; retain distinct objective functions.'}
