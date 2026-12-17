"""Worker-side local SEH client adapter and compatibility exports.

The resident connector is maintained in seh_resident_transport so that its
native entry does not link the external client's loopback TCP server.
"""
from __future__ import annotations

from collections import deque
import socket
import socketserver
import threading
import time
from main_computer.seh.relay import MAX_FRAME, LAB_ID, MAX_WS_BUFFERED_MESSAGES
from websockets.exceptions import ConnectionClosed, InvalidHandshake
from main_computer.slh.seh_resident_transport import SLHSEHConnector, _endpoint, _socket_source_port


class _LocalAdapterHandler(socketserver.BaseRequestHandler):
    def handle(self):
        adapter=self.server
        from websockets.sync.client import connect
        uri=(f'{adapter.seh_url}/v1/seh/lab/client/id/{adapter.lab_id}'
             if adapter.lab_id else f'{adapter.seh_url}/v1/seh/'
             f'{"admin" if adapter.purpose == "admin" else "client"}')
        first_lock=threading.Lock()
        first=[None]
        # Port is the Worker side's ephemeral loopback port, and is NOT a
        # credential or payload identifier. It joins two local timelines.
        peer_port = int(self.request.getpeername()[1])

        def observe(event, *, exc=None, close_code=None):
            row = {'event': event, 'local_port': peer_port,
                   'unix_ns': time.time_ns(), 'monotonic_ns': time.monotonic_ns()}
            if exc is not None:
                row['exception_class'] = type(exc).__name__
                if isinstance(getattr(exc, 'errno', None), int):
                    row['errno'] = exc.errno
                if isinstance(exc, ConnectionClosed):
                    received = getattr(exc, 'rcvd', None)
                    close_code = getattr(received, 'code', None) or close_code
                if isinstance(exc, InvalidHandshake):
                    status = getattr(getattr(exc, 'response', None), 'status_code', None)
                    if isinstance(status, int) and 100 <= status <= 599:
                        row['http_status'] = status
            if isinstance(close_code, int) and 1000 <= close_code <= 4999:
                row['websocket_close_code'] = close_code
            with adapter.stats_lock:
                adapter.connection_events.append(row)

        observe('adapter_tcp_accepted')
        with adapter.stats_lock:
            adapter.relay_peer_ports.pop(peer_port, None)

        def first_close(cause):
            # Record the first observed boundary event, not the downstream
            # side effects of that event. No Worker credentials or TLS bytes.
            with first_lock:
                if first[0] is not None:
                    return
                first[0]=cause
            observe('adapter_first_close_' + cause)
            with adapter.stats_lock:
                adapter.first_close_causes[cause] = adapter.first_close_causes.get(cause, 0) + 1

        try:
            with connect(uri,max_size=MAX_FRAME,max_queue=MAX_WS_BUFFERED_MESSAGES,
                         compression=None,open_timeout=7) as remote:
                try:
                    relay_peer_port = int(remote.socket.getsockname()[1])
                except (OSError, AttributeError, ValueError):
                    relay_peer_port = None
                if relay_peer_port is not None:
                    with adapter.stats_lock:
                        adapter.relay_peer_ports[peer_port] = relay_peer_port
                    observe('adapter_relay_websocket_connected')
                stop=threading.Event()
                def upstream():
                    try:
                        while not stop.is_set():
                            chunk=self.request.recv(65536)
                            if not chunk:
                                observe('worker_tcp_recv_eof')
                                first_close('worker_tcp_eof_first')
                                break
                            remote.send(chunk)
                    except (OSError, ConnectionError, ConnectionClosed) as exc:
                        observe('worker_tcp_read_or_relay_send_exception', exc=exc)
                        first_close('worker_tcp_read_or_relay_send_error_first')
                    finally:
                        stop.set()
                        observe('adapter_initiating_websocket_close')
                        try:remote.close()
                        except (OSError,ConnectionClosed):pass
                reader=threading.Thread(target=upstream,daemon=True)
                reader.start()
                try:
                    for blob in remote:
                        if not isinstance(blob,bytes):
                            first_close('relay_nonbinary_first')
                            break
                        try:
                            self.request.sendall(blob)
                        except OSError as exc:
                            observe('worker_tcp_write_exception', exc=exc)
                            first_close('worker_tcp_write_error_first')
                            raise
                        with adapter.stats_lock:adapter.bytes_forwarded += len(blob)
                    code = getattr(remote, 'close_code', None)
                    observe('relay_websocket_ended', close_code=code)
                    first_close('relay_websocket_ended_first')
                except (OSError, ConnectionError, ConnectionClosed) as exc:
                    observe('relay_receive_or_worker_send_exception', exc=exc)
                    first_close('relay_receive_or_worker_send_error_first')
                finally:
                    stop.set()
                    observe('adapter_initiating_worker_tcp_shutdown')
                    try:self.request.shutdown(socket.SHUT_RDWR)
                    except (OSError,ConnectionClosed):pass
                    reader.join(timeout=2)
        except (OSError,ConnectionError,ConnectionClosed,InvalidHandshake) as exc:
            observe('adapter_websocket_connect_exception', exc=exc)
            first_close('adapter_websocket_connect_error_first')
        finally:
            observe('adapter_handler_finished')


class SEHLocalClientAdapter(socketserver.ThreadingTCPServer):
    allow_reuse_address=False
    daemon_threads=True

    def __init__(self, seh_url: str, *, allow_lab=False, lab_id=None,
                 purpose: str = 'worker'):
        if purpose not in ('worker', 'admin'):
            raise ValueError('Unsupported SEH stream purpose')
        if purpose == 'admin' and lab_id is not None:
            raise ValueError('Administrative transport cannot use isolated lab channels')
        self.purpose = purpose
        _endpoint(seh_url,allow_lab=allow_lab)
        if lab_id is not None and not LAB_ID.fullmatch(lab_id):
            raise ValueError('Invalid isolated SEH lab identifier')
        self.lab_id=lab_id
        self.seh_url=seh_url.rstrip('/')
        self.stats_lock=threading.Lock()
        self.bytes_forwarded=0
        # Counts of first close observations, not inferred remote causes.
        self.first_close_causes={}
        self.connection_events=deque(maxlen=2048)
        self.relay_peer_ports={}
        super().__init__(('127.0.0.1',0),_LocalAdapterHandler)
        self.thread=threading.Thread(target=self.serve_forever,daemon=True)
        self.thread.start()

    def relay_ports_for_worker_ports(self, ports):
        selected=set(ports)
        with self.stats_lock:
            return {self.relay_peer_ports[k] for k in selected if k in self.relay_peer_ports}

    def diagnostics_for_ports(self, ports):
        selected = set(ports)
        with self.stats_lock:
            return [dict(row) for row in self.connection_events
                    if row.get('local_port') in selected]

    def stop(self):
        self.shutdown()
        self.server_close()
        self.thread.join(timeout=4)
