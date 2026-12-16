"""AntiGit client for the shared read-only Revision Control advisory authority."""
import argparse
import json
from pathlib import Path
import sys
from .advisory import advise
from .service import RevisionError


def main(argv,command):
    p=argparse.ArgumentParser(prog='antigit' if command=='inspect' else 'antigit '+command,description='Read-only Revision Control advice; no repository copy or execution.')
    p.add_argument('--source',type=Path)
    p.add_argument('--json',action='store_true')
    p.add_argument('--verbose',action='store_true',help='Show individual untracked file classifications.')
    a=p.parse_args(argv)
    root=(a.source or Path.cwd()).resolve()
    if a.source is None:
        root=next((x for x in (root,*root.parents) if (x/'.git').exists()),root)
    try:
        result=advise(root,intent='review' if command=='inspect' else 'incorporate_incoming')
    except (RevisionError,OSError,ValueError) as e:
        print('AntiGit: '+str(e),file=sys.stderr);return 2
    if a.json: print(json.dumps(result,ensure_ascii=True,indent=2))
    else:
        print('AntiGit — Revision Control advice')
        print('Branch:',result['head']['branch'],'| untracked:',len(result['untracked']),'| staged:',len(result['staged']),'| unstaged:',len(result['unstaged']))
        labels={'include_candidate':'LIKELY ADD','shelf_candidate':'LIKELY SHELF','private_review':'PRIVATE REVIEW'}
        for kind in labels:
            groups=[g for g in result['preservation_groups'] if g['classification']==kind]
            if not groups: continue
            print('\n'+labels[kind]+':',sum(g['count'] for g in groups),'files')
            for g in groups:
                print('  '+g['directory'], '('+str(g['count'])+' files)', '- '+', '.join(g['evidence']))
                if not a.verbose:
                    for name in g['sample']: print('    '+repr(name))
                    if g['count']>len(g['sample']): print('    ... '+str(g['count']-len(g['sample']))+' more')
            if a.verbose:
                for row in result['untracked']:
                    if row['classification']==kind: print('  '+repr(row['path']),'- '+', '.join(row['evidence']))
        if result['untracked']: print('\nCandidates are not approvals. --verbose or --json shows every path; review before adding or shelving.')
        for name in result['conflicts']: print('EXISTING CONFLICT:',repr(name))
        if result['incoming']:
            incoming=result['incoming'];print('Cached upstream relationship:',incoming['relationship'])
            for row in incoming['overlaps']: print('OVERLAP:',repr(row['path']),row['finding'])
            for name in incoming['working_collision_candidates']: print('WORKTREE COLLISION CANDIDATE:',repr(name))
            for name in incoming.get('structural_collision_candidates',[]): print('STRUCTURAL COLLISION CANDIDATE:',repr(name))
        for action in result['actions']: print('RECOMMENDATION:',action.replace('_',' '))
        print('No pocket created; no production operation requested. Remote not contacted; ignored files not enumerated.')
    return 0 if result['actions']==['no_outstanding_action_observed'] else 1
