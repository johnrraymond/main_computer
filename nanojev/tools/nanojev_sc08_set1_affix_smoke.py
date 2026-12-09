"""One affix / one generated description; offline information-retention measurement.
No local model, game simulation, training or interactive input. Standard library only.
"""
from collections import Counter
from pathlib import Path
import argparse
import hashlib
import json
import random
import re
import time


def decode(words, dictionary):
    index = {w: i for i, w in enumerate(dictionary)}
    if len(words) != 88 or any(w not in index for w in words):
        return None
    v = 0
    for word in words:
        v = v * len(dictionary) + index[word]
    return v.to_bytes(100, 'big') if v < (1 << 800) else None


def encode(seed, dictionary):
    v = int.from_bytes(seed, 'big')
    out = []
    for _ in range(88):
        v, i = divmod(v, len(dictionary))
        out.append(dictionary[i])
    if v:
        raise ValueError('insufficient dictionary capacity')
    return list(reversed(out))


def project(text, vocabulary):
    # Exact dictionary tokens only. Does not know the original seed or words.
    return [w for w in re.findall(r"[a-z]+(?:-[a-z]+)*", text.casefold()) if w in vocabulary]


def overlap(a, b):
    return sum((a & b).values())


def lcs(a, b):
    row = [0] * (len(b) + 1)
    for x in a:
        prev = 0
        for j, y in enumerate(b, 1):
            old = row[j]
            row[j] = prev + 1 if x == y else max(row[j], row[j-1])
            prev = old
    return row[-1]


def evaluate(text, source, seed, dictionary, decoys):
    tokens = project(text, set(dictionary))
    decoded = decode(tokens, dictionary)
    obs, target = Counter(tokens), Counter(source)
    score = overlap(obs, target)
    # Decoder scoring rule is independent of target identity. Candidate ranks
    # are evaluated against the known original only after scoring.
    scores = [overlap(obs, Counter(d)) for d in decoys]
    better = sum(s > score for s in scores)
    ties = sum(s == score for s in scores)
    # Every one-position replacement: use exact delta of multiset overlap.
    # The mutants are controls, not additional generated affixes.
    neighbors = Counter()
    per_position = []
    for original in source:
        counts = Counter()
        minus = int(target[original] <= obs[original])
        for alternative in dictionary:
            if alternative == original:
                continue
            plus = int(target[alternative] < obs[alternative])
            delta = plus - minus
            relation = 'better' if delta > 0 else ('tie' if delta == 0 else 'worse')
            counts[relation] += 1
        per_position.append(dict(counts))
        neighbors.update(counts)
    ordered = lcs(source, tokens)
    missing = list((target - obs).elements())
    return {
        'bytes_utf8': len(text.encode('utf-8')),
        'projected_word_count': len(tokens),
        'exact_seed_recovered': decoded == seed,
        'exact_ordered_sequence_recovered': tokens == source,
        'matched_word_occurrences': score,
        'source_word_occurrences': len(source),
        'ordered_subsequence_matches': ordered,
        'missing_word_occurrences': missing,
        'random_candidate_bank': {'size': len(decoys)+1, 'better_than_source': better, 'tied_with_source': ties, 'source_rank_range': [better+1, better+ties+1], 'max_decoy_overlap': max(scores,default=0)},
        'one_word_neighbors': {'total': len(source)*(len(dictionary)-1), 'better_than_source': neighbors['better'], 'tied_with_source': neighbors['tie'], 'worse_than_source': neighbors['worse'], 'source_unique_best': not (neighbors['better'] or neighbors['tie']), 'positions_with_unique_original': sum(c.get('worse',0)==len(dictionary)-1 for c in per_position)},
        'order_control': {'reversed_overlap': overlap(obs,Counter(reversed(source))), 'reversed_lcs': lcs(list(reversed(source)),tokens)},
        'projection': tokens,
    }


def historical_main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report-dir',type=Path)
    args=p.parse_args(argv)
    start=time.perf_counter()
    nanojev=Path(__file__).resolve().parents[1]
    fixtures=nanojev/'fixtures'/'sc08_set1'
    db=(fixtures/'dictionary.json').read_bytes()
    dictionary=json.loads(db)['affixes']
    fixture=json.loads((fixtures/'one_affix.json').read_text(encoding='utf-8'))
    seed=bytes.fromhex(fixture['seed_hex']); source=fixture['affix_words']; description=fixture['description']
    if hashlib.sha256(db).hexdigest()!=fixture['dictionary_sha256']:
        raise ValueError('DICTIONARY_HASH_MISMATCH')
    if len(dictionary)!=576 or len(set(dictionary))!=576 or len(seed)!=100 or len(source)!=88 or encode(seed,dictionary)!=source or decode(source,dictionary)!=seed:
        raise ValueError('SOURCE_ENCODING_MISMATCH')
    # Decoy RNG independent of the affix seed. The scoring decoder sees only
    # candidate words and projected description, not the correct seed.
    rng=random.Random(0x5343303853455431)
    decoys=[encode(rng.getrandbits(800).to_bytes(100,'big'),dictionary) for _ in range(1023)]
    raw=evaluate(' '.join(source),source,seed,dictionary,decoys)
    generated=evaluate(description,source,seed,dictionary,decoys)
    if not raw['exact_seed_recovered'] or not raw['exact_ordered_sequence_recovered']:
        raise RuntimeError('RAW_ROUNDTRIP_FAILED')
    report={'schema':'sc08.set1.affix-retention.v1','status':'COMPLETE','qualification':'LEXICAL_RETENTION_ONLY','dictionary_bytes':len(db),'dictionary_words':len(dictionary),'seed_bytes':len(seed),'seed_bits':len(seed)*8,'seed_sha256':hashlib.sha256(seed).hexdigest(),'fixture':fixture,'raw':raw,'description':generated,'elapsed_seconds':time.perf_counter()-start,'local_model_requests':0,'game_simulation_calls':0,'limitations':['One generated affix only. Random and one-word alternatives are retrieval controls, not generated game variants.','Exact-word projection and multiset overlap are lexical tests, not a learned semantic decoder.','A rank-one result in a finite candidate bank does not establish recovery of 800 bits.','No game execution or beam comparison; no independent model-generated decoder; no claim of linear scaling.','Order-insensitive scoring cannot establish ordered-sequence recovery. Direct roundtrip and ordered-subsequence checks are separate.']}
    out=args.report_dir or nanojev.parent/'runtime'/'reports'/'space-captain-sc08-set1'/'one-affix-v1'
    out.mkdir(parents=True,exist_ok=True)
    path=out/'report.json'; path.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print('SC08 SET1 ONE AFFIX dictionary=576 seed=100 bytes words=88')
    for name,r in [('RAW',raw),('DESCRIPTION',generated)]:
        b=r['random_candidate_bank']; n=r['one_word_neighbors']
        print(f"SC08 {name} bytes={r['bytes_utf8']} overlap={r['matched_word_occurrences']}/88 ordered={r['ordered_subsequence_matches']}/88 exact_seed={r['exact_seed_recovered']} random_rank={b['source_rank_range']}/{b['size']} near_better={n['better_than_source']} near_tied={n['tied_with_source']} near_worse={n['worse_than_source']}")
    print('SC08 RETENTION', 'EXACT' if generated['exact_seed_recovered'] else 'PARTIAL_NOT_EXACT')
    print(f"SC08 COMPLETE seconds={report['elapsed_seconds']:.3f} model_calls=0 report={path}")
    return 0

def main(argv=None):
    import sys
    argv=list(sys.argv[1:] if argv is None else argv)
    if '--historical' in argv:
        argv.remove('--historical')
        return historical_main(argv)
    from tools.nanojev_sc08_set1_honest_smoke import main as live_main
    return live_main(argv)

if __name__=='__main__':
    raise SystemExit(main())
