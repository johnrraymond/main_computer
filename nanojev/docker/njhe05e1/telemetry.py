"""Single-writer stdout protocol. No container writes to the host report mount."""
import json

PREFIX=b'NJHE05E1_TELEMETRY '


def emit(kind, payload):
    print(PREFIX.decode()+json.dumps({'kind':kind,'payload':payload},separators=(',',':')),flush=True)


class Tail:
    """Read append-only host log incrementally; do not depend on atomic rename."""
    def __init__(self):
        self.pos=0; self.pending=b''; self.progress={}; self.final=None
    def feed(self, chunk):
        lines=(self.pending+chunk).split(b'\n'); self.pending=lines.pop()
        for line in lines:
            if not line.startswith(PREFIX): continue
            event=json.loads(line[len(PREFIX):]); kind=event['kind']; data=event['payload']
            if not isinstance(data,dict): raise ValueError('TELEMETRY_PAYLOAD')
            if kind=='progress': self.progress=data
            elif kind=='final':
                if self.final is not None: raise ValueError('DUPLICATE_FINAL_REPORT')
                self.final=data
            else: raise ValueError('UNKNOWN_TELEMETRY_KIND')
    def poll(self,path):
        try:
            with path.open('rb') as f:
                f.seek(self.pos); chunk=f.read(); self.pos=f.tell()
        except OSError: return
        self.feed(chunk)


def progress(r):
    return {k:r.get(k) for k in ('case','status','current_node','phase','completed_nodes','total_nodes','intermediate_decryptions','bootstrap_calls','peak_stage_runtime_bytes','peak_process_rss_bytes','peak_container_cgroup_memory_bytes','plan_sha256')}


def finish_report(r, local_save, path):
    # Preserve authoritative local file and transmit result after it was saved.
    local_save(path,r); emit('final',r)
