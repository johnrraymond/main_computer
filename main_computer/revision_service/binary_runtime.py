"""Lifecycle-owned official release receiver. Never starts an unaccepted service."""
from __future__ import annotations
import threading
from pathlib import Path
from .official_binaries import OfficialBinaries
from .service import RevisionError


def start_receiver(server, *, safe_mode, interval=3600):
    svc=OfficialBinaries(Path(server.debug_root)/'runtime'/'revision-service')
    stop=threading.Event()
    def receive():
        while not stop.is_set():
            try:
                state=svc.status()
                if safe_mode:state=svc.safe_mode(cancelled=stop.is_set)
                elif state['autoUpdate']:state=svc.pull_latest(automatic=True,cancelled=stop.is_set)
                server.signal('revision-binary-receiver',status=state['cache'],revision=state['active'],auto_update=state['autoUpdate'],native_execution='NOT_SERVICE_CERTIFIED',offline=state.get('offline',False))
            except (RevisionError,OSError,ValueError) as exc:
                server.signal('revision-binary-receiver-blocked',code=getattr(exc,'code',type(exc).__name__),detail=str(exc),native_execution='NOT_STARTED')
            if stop.wait(interval):break
    thread=threading.Thread(target=receive,name='revision-binary-receiver',daemon=True)
    thread.start()
    return stop,thread


def stop_receiver(handle):
    stop,thread=handle;stop.set();thread.join(timeout=2)
