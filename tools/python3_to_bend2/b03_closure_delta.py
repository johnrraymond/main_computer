"""Compare closure audits without mistaking disappearing diagnostics for native proof."""
import argparse
from collections import Counter
import json
from pathlib import Path


def compare(baseline, candidate):
    for key in ('schema', 'entry', 'without_temporal'):
        if baseline[key] != candidate[key]:
            raise ValueError(f'incomparable audit inputs: {key}')
    old_inputs, new_inputs = baseline['input_sha256'], candidate['input_sha256']
    changed_inputs = sorted(k for k in old_inputs.keys() | new_inputs.keys() if old_inputs.get(k) != new_inputs.get(k))
    if any(not k.startswith('tools/python3_to_bend2/') for k in changed_inputs):
        raise ValueError('incomparable production input hashes')
    def sites(report):
        return Counter((s['path'], s['line'], s['column'], s['message'])
                       for g in report['blocker_groups'] for s in g['sites'])
    def records(counter):
        return [dict(path=k[0], line=k[1], column=k[2], message=k[3], count=n)
                for k,n in sorted(counter.items(), key=lambda item: repr(item[0]))]
    old, new = sites(baseline), sites(candidate)
    return dict(schema='py3-bend2.closure-delta.v1', production_promotion=False,
                changed_compiler_inputs=changed_inputs, baseline_summary=baseline['summary'], candidate_summary=candidate['summary'],
                baseline_strict=baseline['strict'], candidate_strict=candidate['strict'],
                no_longer_reported=records(old-new), persistent=records(old&new),
                newly_reported=records(new-old),
                counts=dict(no_longer_reported=sum((old-new).values()), persistent=sum((old&new).values()), newly_reported=sum((new-old).values())),
                limitation='Diagnostic changes may reflect changed observation coverage or message text; neither disappearance nor new appearance proves a fix or regression. Native verification is separate.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('baseline',type=Path);p.add_argument('candidate',type=Path)
    a=p.parse_args()
    print(json.dumps(compare(json.loads(a.baseline.read_text(encoding='utf8')),json.loads(a.candidate.read_text(encoding='utf8'))),indent=2))

if __name__=='__main__':main()
