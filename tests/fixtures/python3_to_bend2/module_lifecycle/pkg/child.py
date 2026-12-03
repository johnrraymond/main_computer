import pkg
from pkg import first
observed = first[0]

def read_final():
    return pkg.final

def snapshot():
    return first is pkg.first
