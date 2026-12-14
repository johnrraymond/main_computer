"""Infer preservation intent from the topology of the actual Git index.

No content access, mutation, copy, or remote access. Evidence, not approval.
"""
from collections import defaultdict, Counter
from pathlib import PurePosixPath
import re


def classify(untracked, tracked, changed=()):
    """Paths are raw Git path bytes; no platform filesystem normalization."""
    dirs = defaultdict(Counter)
    for path in set(tracked):
        parts = path.split(b'/')
        for i in range(1, len(parts)):
            dirs[b'/'.join(parts[:i])]['descendants'] += 1
        if len(parts)>1:
            d=dirs[b'/'.join(parts[:-1])]
            d['direct'] += 1
            d['ext:'+PurePosixPath(parts[-1].decode('utf-8','surrogateescape')).suffix.lower()] += 1
    changed_parents={p.rpartition(b'/')[0] for p in changed}
    groups=defaultdict(list)
    items=[]
    for row in sorted(untracked,key=lambda r:bytes.fromhex(r['path_hex'])):
        path=bytes.fromhex(row['path_hex']); parts=path.split(b'/')
        name=parts[-1].decode('utf-8','surrogateescape'); lower=name.lower()
        parent=b'/'.join(parts[:-1]); anchors=[b'/'.join(parts[:i]) for i in range(1,len(parts)) if b'/'.join(parts[:i]) in dirs]
        anchor=anchors[-1] if anchors else b''
        peer=dirs.get(parent,{})
        sensitive=(lower in ('.env','.netrc','.npmrc','.pypirc','id_rsa','id_ed25519','credentials.json','secrets.json') or lower.startswith('.env.') or lower.endswith(('.pem','.key','.pfx','.p12')))
        generated=any(p.lower() in (b'__pycache__',b'.pytest_cache',b'node_modules',b'.venv',b'graphify-out') for p in parts[:-1]) or lower.endswith(('.pyc','.log','.jsonl','.tmp','.zip','.bak'))
        reasons=[]
        if sensitive:
            kind='private_review'; recommendation='preserve_privately_do_not_stage'; reasons.append('sensitive_filename_candidate')
        elif generated:
            kind='shelf_candidate'; recommendation='review_for_shelf_or_local_exclusion'; reasons.append('generated_or_transient_name')
        elif anchor:
            kind='include_candidate'; recommendation='review_for_selected_add'; reasons.append('tracked_parent_directory' if anchor==parent else 'new_subtree_within_tracked_directory')
        elif len(parts)==1:
            kind='shelf_candidate'; recommendation='review_for_shelf'; reasons.append('untracked_root_file')
        else:
            kind='shelf_candidate'; recommendation='review_for_shelf'; reasons.append('entirely_untracked_top_level_tree')
        if anchor and peer.get('direct',0): reasons.append('tracked_siblings')
        if anchor and peer.get('ext:'+PurePosixPath(name).suffix.lower(),0): reasons.append('matching_tracked_file_type')
        if anchor and parent in changed_parents: reasons.append('tracked_work_changed_in_same_directory')
        if len(parts)==1: group='(repository root)'
        elif not anchor: group=parts[0].decode('utf-8','replace')+'/'
        elif parent==anchor: group=parent.decode('utf-8','replace')+'/'
        else: group=b'/'.join(parts[:len(anchor.split(b'/'))+1]).decode('utf-8','replace')+'/'
        item=dict(row,classification=kind,recommendation=recommendation,evidence=reasons,tracked_ancestor=anchor.decode('utf-8','replace') or None,tracked_direct_siblings=peer.get('direct',0),group=group)
        items.append(item);groups[kind,group].append(item)
    summaries=[{'classification':kind,'directory':group,'count':len(rows),'sample':[r['path'] for r in rows[:3]],'evidence':sorted({e for r in rows for e in r['evidence']})} for (kind,group),rows in sorted(groups.items())]
    return items,summaries,dict(Counter(r['classification'] for r in items))
