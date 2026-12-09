"""Measurement and acceptance contracts shared by NJHE05 host and container."""
import json
import math
import os
from pathlib import Path

MODEL = 'Qwen/Qwen3-0.6B'
REVISION = 'c1899de289a04d12100db370d81485cdf75e47ca'
CERIUM_COMMIT = '6b487041f69bcd04fb2138b8be87635ddeb128d6'
SLOTS = 32768
WIDTH = 4096
LANES = SLOTS // WIDTH
TOKENS = 4
PROMPTS = ('The red key opens the door.', 'The blue key closes the door.')

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def save(path, data):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    os.replace(tmp, path)

def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def bytes_under(path):
    return sum(p.stat().st_size for p in Path(path).rglob('*') if p.is_file() and not p.is_symlink())

def pct(a, b):
    if a is None or b is None or not (math.isfinite(a) and math.isfinite(b)) or b <= 0:
        return None
    return 100 * a / b

def accuracy(actual, reference):
    import numpy as np
    a, b = np.asarray(actual, dtype=np.float64), np.asarray(reference, dtype=np.float64)
    require(a.shape == b.shape and np.isfinite(a).all() and np.isfinite(b).all(), 'DIFFERENTIAL_SHAPE_OR_NONFINITE')
    an, bn = np.linalg.norm(a, axis=-1), np.linalg.norm(b, axis=-1)
    require((an > 0).all() and (bn > 0).all(), 'DIFFERENTIAL_ZERO_NORM')
    rel = float((np.linalg.norm(a-b, axis=-1)/bn).max())
    cos = float(((a*b).sum(axis=-1)/(an*bn)).min())
    return dict(max_abs=float(np.abs(a-b).max()), worst_token_relative_l2=rel,
                min_token_cosine=cos, accepted=rel <= .05 and cos >= .995)

def compare(native, trial):
    # No ratios from partial graph runs or mismatched batches.
    if not (trial.get('status') == 'PASS_FULL' and trial.get('completed_nodes') == 365
            and trial.get('accuracy', {}).get('accepted') is True and trial.get('intermediate_decryptions') == 0):
        return None
    n = next((r for r in native['batches'] if r['batch'] == trial['batch'] and r['status'] == 'PASS'), None)
    if n is None:
        return None
    t=trial['timing']
    matched=n.get('by_offset',{}).get(str(trial.get('offset',0)))
    if matched is None: return None
    native_seconds=matched['median_worker_seconds']; worker=t['worker_seconds']
    total=t['encrypt_seconds']+worker+t['worker_load_seconds']+t['decrypt_seconds']
    raw_precision=next((v for v in native.get('checkpoint_precision_benchmark',{}).get('batches',[]) if v['batch']==trial['batch'] and v['status']=='PASS'),None)
    raw_matched=raw_precision.get('by_offset',{}).get(str(trial.get('offset',0))) if raw_precision else None
    raw_seconds=raw_matched['median_worker_seconds'] if raw_matched else None
    return dict(batch=trial['batch'], raw_baseline_percent=100,
                worker_execution_latency_percent_of_checkpoint_precision=pct(worker,raw_seconds),
                staged_worker_with_load_percent_of_checkpoint_precision=pct(worker+t['worker_load_seconds'],raw_seconds),
                end_to_end_percent_of_checkpoint_precision=pct(total,raw_seconds),
                worker_throughput_percent_of_checkpoint_precision=pct(trial['batch']/worker,raw_matched['requests_per_second']) if raw_matched and worker>0 else None,
                worker_execution_latency_percent=pct(worker,native_seconds),
                staged_worker_with_load_latency_percent=pct(worker+t['worker_load_seconds'],native_seconds),
                end_to_end_excluding_compilation_and_encoding_percent=pct(total,native_seconds),
                full_cold_trial_wall_percent=pct(trial.get('trial_wall_seconds'),native_seconds+native.get('native_cpu_model_load_seconds',0)+native.get('native_gpu_model_transfer_seconds',0)),
                worker_throughput_percent=pct(trial['batch']/worker,matched['requests_per_second']) if worker>0 else None,
                staged_worker_throughput_percent=pct(trial['batch']/(worker+t['worker_load_seconds']),matched['requests_per_second']) if worker+t['worker_load_seconds']>0 else None,
                requester_crypto_seconds=t['encrypt_seconds']+t['decrypt_seconds'],
                requester_crypto_percent_of_encrypted_cycle=pct(t['encrypt_seconds']+t['decrypt_seconds'],total),
                cumulative_generated_runtime_bytes_percent_of_raw_decoder_fp32=pct(trial.get('sum_generated_runtime_bytes'),native['decoder_fp32_bytes']),
                cumulative_generated_runtime_bytes_percent_of_full_checkpoint=pct(trial.get('sum_generated_runtime_bytes'),native['checkpoint_file_bytes']),
                cumulative_generated_code_and_metadata_percent_of_raw_decoder_fp32=pct(trial.get('runtime_breakdown',{}).get('library_and_metadata_bytes'),native['decoder_fp32_bytes']),
                peak_stage_runtime_bytes_percent_of_raw_decoder_fp32=pct(trial.get('peak_stage_runtime_bytes'),native['decoder_fp32_bytes']),
                sampled_gpu_device_used_percent=pct(trial.get('peak_gpu_device_used_bytes'),n.get('sampled_gpu_device_used_bytes')),
                note='Worker execution includes transfer and encrypted output collection; staged load is separate. Cold trial includes handoff preflight, compilation, encoding and keys. Cumulative artifact size includes repeated per-stage keys/weights; not a single resident model. GPU device memory is sampled, includes other processes and is not allocator peak. Host/container RSS is reported separately, not divided. No network or embedding cost on either side.')

def pack(values):
    import numpy as np
    a = np.asarray(values, dtype=np.float64)
    require(a.ndim == 2 and a.shape[0] <= LANES and a.shape[1] <= WIDTH, 'PACK_SHAPE')
    out = np.zeros((WIDTH, LANES), dtype=np.float64)
    out[:a.shape[1], :a.shape[0]] = a.T
    return out.reshape(-1)

def unpack(values, batch, width):
    import numpy as np
    v = np.asarray(values)
    require(v.size == SLOTS and 1 <= batch <= LANES and 1 <= width <= WIDTH, 'UNPACK_SHAPE')
    return v.reshape(WIDTH, LANES)[:width, :batch].T

def diagonal(weight, k, giant, period=WIDTH):
    """For left rotation k, row i consumes column (i+k)%period.
    Pre-rotate each diagonal by -giant for the BSGS accumulation.
    """
    import numpy as np
    w = np.asarray(weight)
    rows, cols = w.shape
    require(rows <= period and cols <= period, 'LINEAR_SHAPE')
    i = np.arange(rows)
    j = (i+k) % period
    valid = j < cols
    d = np.zeros(period, dtype=np.float64)
    d[i[valid]] = w[i[valid], j[valid]]
    return np.roll(d, giant)

def diagonal_offsets(rows, cols, period=WIDTH):
    require(0 < rows <= period and 0 < cols <= period, 'LINEAR_SHAPE')
    return sorted({k % period for k in range(-(rows-1), cols)})


def partial_node_comparisons(native, trial):
    if trial.get('batch')!=1: return []
    times=native.get('native_node_cuda_event_seconds_batch1',{}).get(str(trial.get('offset',0)),{})
    result=[]
    for n in trial.get('nodes',[]):
        raw=times.get(n['node']); enc=n.get('timing',{}).get('worker_seconds')
        if raw is not None and enc is not None:
            result.append(dict(node=n['node'],native_gpu_event_seconds=raw,encrypted_worker_wall_seconds=enc,latency_percent=pct(enc,raw),accuracy_status='NOT_INDEPENDENTLY_DECRYPTED',scope='node only; wall time versus CUDA event, not full-model or accuracy acceptance'))
    return result
