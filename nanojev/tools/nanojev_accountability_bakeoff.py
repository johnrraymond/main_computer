"""NJLV27: accountability technique bake-off (arithmetic over measured inputs).

Compares plausible single-generator accountability techniques on detection
probability per cheat, defender bytes/compute, and the stake multiple at
which deterrence breaks even. Inputs are the measured NJLV23-26 numbers;
every assumption is printed in the report. This is a calculator over
evidence, not a new experiment: WEC detection figures come from the
monitor-agent live runs (digit-flip tamper shape) and are labeled as such.
Report + HTML graphs land under runtime/reports/nanojev-latent/NJLV27/.
"""
import argparse, html, json, math, sys
from pathlib import Path
from tools import nanojev_qwen_private_verification as P

# Measured inputs (2026-12-21 unless noted).
MEASURED = dict(
    cells=840,                 # NJLV23: 30 positions x 28 layers, 12 tokens
    bad_cells=1,               # NJLV24/25: exactly one, any layer
    generating_positions=12,
    cell_open_bytes_16=8_465_088,   # NJLV23 reported opened bytes, 16 cells
    aggregate_bytes_int16=29_245_440,  # NJLV26: 14.62 MB int8 x2
    teacher_forced_ms=283,     # NJLV11B batched, GPU
    teacher_forced_bytes=144,  # NJLV11B payload
    attack_evals=14,           # NJLV25 gradient attacker, layer 0
    wec_detected=66, wec_total=66,     # monitor live: 36/36 + 30/30 digit-flip
    wec_false_flags=0, wec_natural=174,  # 84 + 90 natural passed
)


def escape(total, bad, k):
    return math.comb(total - bad, k) / math.comb(total, k) if total - bad >= k else 0.0


def techniques(m=MEASURED):
    tf_s = m['teacher_forced_ms'] / 1000.0
    rows = []
    def add(name, detection, bytes_, compute_s, evidence, note):
        rows.append(dict(
            technique=name, detection=detection, defender_bytes=bytes_,
            defender_compute_s=compute_s,
            stake_multiple=(1.0 / detection if detection > 0 else None),
            evidence=evidence, note=note))
    add('cell random-16', 1 - escape(m['cells'], m['bad_cells'], 16),
        m['cell_open_bytes_16'], None, 'measured NJLV23-25',
        'one bad cell hides among 840')
    add('cell tail-1 mandatory', 0.0, None, None, 'measured NJLV25',
        'accepts any injection below final layer')
    add('cell decision-column (28 cells)',
        1.0 / m['generating_positions'],
        m['cell_open_bytes_16'] * 28 / 16, None, 'derived NJLV25',
        'sample one generating position, check all layers')
    add('aggregate residual (int16 opening)', 1.0,
        m['aggregate_bytes_int16'], 0.01, 'measured NJLV26',
        'detection certain; bytes are the cost; int8 precision insufficient')
    add('exhaustive teacher-forced', 1.0, m['teacher_forced_bytes'], tf_s,
        'measured NJLV11B', 'the baseline every variant must beat')
    for rate in (0.02, 0.10):
        add(f'response-sample re-execution {rate:.0%}', rate,
            m['teacher_forced_bytes'] * rate, tf_s * rate,
            'derived NJLV11B',
            'concentrate budget: verify sampled responses exhaustively')
    add('replication (2 workers, sampled 10%)', 0.10,
        m['teacher_forced_bytes'] * 0.10, tf_s * 0.10,
        'derived; collusion excluded',
        'disagreement triggers exhaustive check; duplicate compute sampled')
    add('WEC surprisal + forced completion check',
        m['wec_detected'] / m['wec_total'], None, None,
        'measured monitor live 2026-12-21, digit-flip tamper only',
        f"{m['wec_detected']}/{m['wec_total']} detected, "
        f"{m['wec_false_flags']}/{m['wec_natural']} false flags; "
        'same-model blind spots unmeasured')
    return rows


def render_html(rows, m):
    def bars(key, fmt, log=False):
        vals = [(r['technique'], r[key]) for r in rows if r[key] is not None]
        mx = max(v for _, v in vals) or 1
        out = []
        for name, v in vals:
            w = (math.log10(v + 1) / math.log10(mx + 1) if log else v / mx) * 100
            out.append(f'<div class="row"><span class="name">{html.escape(name)}</span>'
                       f'<span class="bar" style="width:{w:.1f}%"></span>'
                       f'<span class="val">{fmt(v)}</span></div>')
        return '\n'.join(out)
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>NJLV27 accountability bake-off</title>
<style>body{{font-family:system-ui,sans-serif;margin:2em;max-width:900px}}
.row{{display:flex;align-items:center;gap:.5em;margin:.2em 0}}
.name{{width:300px;text-align:right;font-size:.85em}}
.bar{{display:inline-block;height:1em;background:#4a7;min-width:2px}}
.val{{font-size:.85em}} h2{{margin-top:1.5em}}</style></head><body>
<h1>NJLV27 accountability bake-off</h1>
<p>Measured inputs: {m['cells']} cells, {m['bad_cells']} bad cell (NJLV24/25),
attacker ~{m['attack_evals']} gradient evaluations, teacher-forced
{m['teacher_forced_ms']} ms / {m['teacher_forced_bytes']} B (NJLV11B).
WEC figures are monitor-agent live runs, digit-flip tamper shape only.</p>
<h2>Detection probability per cheat</h2>
{bars('detection', lambda v: f'{v:.1%}')}
<h2>Defender bytes per response (log scale)</h2>
{bars('defender_bytes', lambda v: f'{v:,.0f} B', log=True)}
<h2>Stake multiple for deterrence break-even (log scale)</h2>
{bars('stake_multiple', lambda v: f'{v:.1f}x gain', log=True)}
</body></html>"""


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__)
    a.parse_args(argv)
    rows = techniques()
    out_dir = P.L.ROOT / 'runtime/reports/nanojev-latent' / 'NJLV27'
    out_dir.mkdir(parents=True, exist_ok=True)
    report = dict(measured_inputs=MEASURED, techniques=rows,
                  kill_criterion='survive only if detection per defender '
                                 'cost beats teacher-forced baseline 10x '
                                 'at a plausible stake')
    (out_dir / 'bakeoff.json').write_text(json.dumps(report, indent=2),
                                          encoding='utf-8')
    page = out_dir / 'bakeoff.html'
    page.write_text(render_html(rows, MEASURED), encoding='utf-8')
    print(json.dumps(report, indent=2))
    print(f'NJLV27 bake-off graphs: {page}', file=sys.stderr)


if __name__ == '__main__':
    main()
