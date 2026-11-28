"""Windows interactive shell with bounded replay; no extra network listener."""
from __future__ import annotations
import os
import shutil
import threading
import time

LIMIT = 262144

class InteractiveShell:
    def __init__(self, record):
        self.record = record
        self.busy = False
        self.pty = None
        self.lock = threading.RLock()
        self.output_lock = threading.Lock()
        self.output = record.get('pty_scrollback','')[-LIMIT:]
        self.offset = 0
        # Checkpointed bytes describe a previous terminal screen. Preserve the
        # generation boundaries independently of the byte stream so the next
        # shell's absolute cursor positions cannot overwrite that history.
        raw = record.get('pty_scrollback', '')
        trim = len(raw) - len(self.output)
        self.boundaries = sorted({int(n)-trim for n in record.get('pty_boundaries', [])
                                  if isinstance(n, int) and trim < n <= len(raw)})
        if self.output and len(self.output) not in self.boundaries:
            self.boundaries.append(len(self.output))
        self.record['pty_boundaries'] = self.boundaries[:]
        self.closed = False

    def start(self):
        if self.pty is not None:
            if not self.pty.isalive(): raise RuntimeError('Interactive shell exited; create a new session')
            return
        if self.closed: raise RuntimeError('Interactive session closed')
        if os.name != 'nt': raise RuntimeError('ConPTY requires Windows')
        from winpty import PTY
        executable = shutil.which('powershell.exe')
        if not executable: raise RuntimeError('PowerShell not found')
        # Explicit native backend, without PtyProcess's auxiliary TCP socket.
        pty = PTY(self.record.get('cols', 80), self.record.get('rows', 24), backend=0)
        pty.spawn(executable, cwd=self.record['cwd'], cmdline=' -NoLogo -NoProfile')
        self.pty = pty
        def reader():
            try:
                while not self.closed:
                    data = pty.read(blocking=False)
                    if data:
                        with self.output_lock:
                            self.output += data
                            if len(self.output)>LIMIT:
                                excess=len(self.output)-LIMIT
                                self.output=self.output[excess:]; self.offset+=excess
                            self.boundaries = [n for n in self.boundaries if n > self.offset]
                            self.record['pty_scrollback']=self.output
                            self.record['pty_boundaries']=[n-self.offset for n in self.boundaries]
                    elif pty.iseof(): break
                    else: time.sleep(.025)
            except Exception:
                pass
        threading.Thread(target=reader, daemon=True).start()

    def interact(self, action, body):
        with self.lock:
            self.start()
            if action=='pty-input':
                data=body.get('data')
                if not isinstance(data,str) or len(data)>8192: raise ValueError('Invalid PTY input')
                self.pty.write(data)
            elif action=='pty-resize':
                cols=max(2,min(300,int(body['cols']))); rows=max(2,min(150,int(body['rows'])))
                self.pty.set_size(cols,rows); self.record.update(cols=cols,rows=rows)
            with self.output_lock:
                end=self.offset+len(self.output)
                cursor=int(body.get('cursor',0)); reset=cursor<self.offset or cursor>end
                cursor=self.offset if reset else cursor
                # Return Python character offsets as opaque cursors; JS never computes them.
                data=self.output[cursor-self.offset:cursor-self.offset+16384]
                return {'data':data,'cursor':cursor+len(data),'reset':reset,'restart_boundaries':[n-cursor for n in self.boundaries if cursor<=n<cursor+len(data)],'pid':self.pty.pid,'cols':self.record.get('cols',80),'rows':self.record.get('rows',24)}

    def close(self):
        with self.lock:
            self.closed=True
            if self.pty is not None:
                import psutil
                try:
                    process=psutil.Process(self.pty.pid)
                    if self.pty.isalive():
                        process.kill(); process.wait(5)
                except psutil.NoSuchProcess: pass
                finally:
                    try:self.pty.cancel_io()
                    except Exception:pass
