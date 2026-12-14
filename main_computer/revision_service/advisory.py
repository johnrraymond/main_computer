"""Read-only shared Revision Control intelligence. No operation rehearsal or writes.

Git is used for bounded observations of refs, trees, blobs and the index/worktree.
The intent and consequence analysis here is independent of Git execution.
"""
from __future__ import annotations

from difflib import SequenceMatcher
from pathlib import Path
import re

from .service import Git, RevisionError, fail
from .preservation import classify

MAX_TEXT_BYTES = 128 * 1024
MAX_TEXT_LINES = 2000
MAX_OVERLAPS = 24


def content_relation(base: bytes, local: bytes, incoming: bytes) -> str:
    """Conservative text-delta analysis, not a claim of Git merge equivalence."""
    if local == incoming:
        return 'identical'
    if local == base or incoming == base:
        return 'one_side_changed'
    if sum(map(len, (base, local, incoming))) > MAX_TEXT_BYTES:
        return 'unqualified_size'
    try:
        if any(b'\0' in x for x in (base, local, incoming)):
            return 'unqualified_binary'
        a, b, c = (x.decode('utf-8').splitlines(keepends=True) for x in (base, local, incoming))
    except UnicodeError:
        return 'unqualified_binary'
    if len(a)+len(b)+len(c) > MAX_TEXT_LINES:
        return 'unqualified_size'
    # Repeated base lines can make correspondence ambiguous. Do not claim
    # clean alignment for those cases until a stronger analyzer is qualified.
    def delta(other):
        return [(i,j,tuple(other[k:l])) for tag,i,j,k,l in SequenceMatcher(None,a,other,autojunk=False).get_opcodes() if tag!='equal']
    if len(set(a)) != len(a):
        return 'unqualified_alignment'
    left, right = delta(b), delta(c)
    for x in left:
        for y in right:
            if x == y:
                continue
            if x[0] == y[0] and x[1] == y[1]:
                return 'competing_edits'
            # Touching ranges are deliberately not declared compatible. Git
            # can combine adjacent edits into one conflict region.
            if x[1] >= y[0] and y[1] >= x[0]:
                return 'overlapping_or_adjacent_edits'
    return 'disjoint_text_edits_candidate'


def _paths(git, root, a, b):
    raw = git.run(root,'diff-tree','--no-commit-id','--name-only','-r','-z','--no-renames','--no-ext-diff','--no-textconv',a,b,'--')[1]
    return {p for p in raw.split(b'\0') if p}


def _entry(git, root, rev, path):
    raw=git.run(root,'--literal-pathspecs','ls-tree','-z',rev,'--',path.decode('utf-8'))[1]
    for row in raw.split(b'\0'):
        if row:
            meta, _, name = row.partition(b'\t')
            if name==path:
                mode, kind, oid=meta.split()
                return mode,kind,oid
    return None


def _overlap(git, root, base, local, incoming, path):
    try:
        rows=[_entry(git,root,rev,path) for rev in (base,local,incoming)]
        a,b,c=rows
        if b==c: return 'identical'
        if any(x is None for x in rows): return 'structural_conflict_candidate'
        if any(x[1]!=b'blob' or x[0] not in (b'100644',b'100755') for x in rows) or len({x[0] for x in rows})!=1:
            return 'unqualified_entry_or_mode'
        sizes=[int(git.run(root,'cat-file','-s',x[2].decode())[1]) for x in rows]
        if sum(sizes)>MAX_TEXT_BYTES: return 'unqualified_size'
        data=[git.run(root,'cat-file','blob',x[2].decode(),output_limit=MAX_TEXT_BYTES)[1] for x in rows]
        if list(map(len,data))!=sizes: return 'unqualified_observation'
        return content_relation(*data)
    except (UnicodeError,ValueError,RevisionError):
        return 'unqualified_observation'


def _collision(a,b):
    # Exact case and directory/file collisions; case-folded comparisons are
    # conservative for Windows. No quadratic comparison across large trees.
    fold=lambda p: p.decode('utf-8','surrogateescape').casefold()
    left={fold(p) for p in a}; right={fold(p) for p in b}
    prefixes=lambda paths: {p[:i] for p in paths for i,c in enumerate(p) if c=='/'}
    return sorted((left & right)|(prefixes(left)&right)|(left&prefixes(right)))


def _incoming(git,root,head,headers,changes):
    result={'remote_freshness':'cached_only_not_contacted','qualification':'bounded_candidate_analysis_not_native_merge_equivalence','relationship':'unknown','recommendation':'inspect_upstream_configuration','overlaps':[],'working_collision_candidates':[]}
    if (root/'.git'/'shallow').exists():
        result.update(relationship='unqualified_shallow_history',recommendation='review_incomplete_history');return result
    if not head['head_oid'] or not headers.get('branch.upstream'):
        return result
    local=head['head_oid']
    rc,raw=git.run(root,'rev-parse','--verify','@{upstream}^{commit}',allow=(0,128))
    if rc: return result
    incoming=raw.strip().decode('ascii')
    result.update(local_oid=local,upstream_oid=incoming,upstream=headers['branch.upstream'])
    rc,raw=git.run(root,'merge-base','--all',local,incoming,allow=(0,1))
    bases=raw.splitlines()
    if rc or len(bases)!=1:
        result.update(relationship='no_unique_merge_base',recommendation='review_graph_before_integration');return result
    base=bases[0].decode('ascii')
    relationship='equal' if local==incoming else 'behind' if base==local else 'ahead' if base==incoming else 'diverged'
    result.update(relationship=relationship,merge_base=base)
    if relationship in ('equal','ahead'):
        result['recommendation']='no_cached_incoming_work';return result
    left,right=_paths(git,root,base,local),_paths(git,root,base,incoming)
    overlapping=sorted(left&right)
    result.update(local_changed_paths=len(left),incoming_changed_paths=len(right),overlap_count=len(overlapping),overlap_analysis_truncated=len(overlapping)>MAX_OVERLAPS)
    for path in overlapping[:MAX_OVERLAPS]:
        result['overlaps'].append({'path':path.decode('utf-8','replace'),'path_hex':path.hex(),'finding':_overlap(git,root,base,local,incoming,path)})
    working={bytes.fromhex(row['path_hex']) for row in changes if row['kind']!='ignored'}
    working.update(bytes.fromhex(row['original_path_hex']) for row in changes if 'original_path_hex' in row)
    result['working_collision_candidates']=_collision(working,right)
    structural=_collision(left-set(overlapping),right-set(overlapping))
    result['structural_collision_candidates']=structural
    risks=any(x['finding'] not in ('identical','one_side_changed','disjoint_text_edits_candidate') for x in result['overlaps'])
    if risks or structural or result['overlap_analysis_truncated']:
        result['recommendation']='review_conflict_or_unqualified_overlap'
    elif result['working_collision_candidates']:
        result['recommendation']='preserve_local_work_before_integration'
    elif relationship=='behind':
        result['recommendation']='fast_forward_candidate_after_fresh_remote_check'
    else:
        result['recommendation']='review_integration_alternatives'
    return result


def advise(root, *, intent='review', git=None):
    """Shared entry point for registry-bound app reads and local CLI reads."""
    if intent not in ('review','incorporate_incoming'):
        fail('UNKNOWN_ADVISORY_INTENT','Unsupported advisory intent.')
    root=Path(root).resolve();git=git or Git()
    head=git.state(root)
    status=git.changes(root,summaries=False)
    rows=status['changes'];headers=status['headers']
    candidates=[{'path':r['path'],'path_hex':r['path_hex']} for r in rows if r['kind']=='untracked']
    tracked=git.run(root,'ls-files','--cached','-z',output_limit=16*1024*1024)[1].split(b'\0') if candidates else []
    untracked,groups,counts=classify(candidates,(p for p in tracked if p),(bytes.fromhex(r['path_hex']) for r in rows if r['kind'] in ('ordinary','rename_or_copy')))
    conflicts=[r['path'] for r in rows if r['kind']=='unmerged']
    staged=[r['path'] for r in rows if r['kind'] not in ('ignored','untracked','unmerged') and r['index_status']!='.']
    unstaged=[r['path'] for r in rows if r['kind'] not in ('ignored','untracked','unmerged') and r['worktree_status']!='.']
    actions=[]
    if conflicts: actions.append('resolve_existing_conflicts')
    if untracked: actions.append('review_untracked_for_preservation')
    if counts.get('include_candidate'): actions.append('review_selected_add_candidates')
    if counts.get('shelf_candidate'): actions.append('review_shelf_candidates')
    if counts.get('private_review'): actions.append('review_private_preservation_without_staging')
    if staged or unstaged: actions.append('review_selected_work_before_commit_or_shelf')
    incoming=None
    if intent=='incorporate_incoming':
        incoming=_incoming(git,root,head,headers,rows)
        actions.append(incoming['recommendation'])
    else:
        ab=headers.get('branch.ab','')
        match=re.fullmatch(r'\+(\d+) -(\d+)',ab)
        if match:
            a,b=map(int,match.groups())
            if b: actions.append('analyze_incoming_work')
            elif a: actions.append('review_publication')
        else: actions.append('upstream_not_established')
    if not actions: actions=['no_outstanding_action_observed']
    return {'schema':'revision-advice-v1','intent':intent,'head':head,'state_token':status['state_token'],'untracked':untracked,'preservation_groups':groups,'preservation_counts':counts,'staged':staged,'unstaged':unstaged,'conflicts':conflicts,'actions':actions,'incoming':incoming,'remote_freshness':'cached_only_not_contacted','atomic_snapshot':False,'production_write_requested':False,'pocket_created':False,'approval':False,'limitations':['ignored_content_not_enumerated','topology_and_filename_heuristics_not_content_review','no_live_remote_observation','no_native_merge_equivalence','rename_attributes_and_submodule_behavior_unqualified','no_rebase_or_push_analysis','observations_not_atomic']}
