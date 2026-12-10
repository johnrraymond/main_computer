"""Regression for the SLH unbuffered WebSocket writer and FILE dispatch."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def flush_writer(writer):
    return writer.flush()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def send_frame(self, opcode, payload):
        length = len(payload)
        if length < 126:
            header = bytes([0x80 | opcode, length])
        elif length < 65536:
            header = bytes([0x80 | opcode, 126]) + length.to_bytes(2, "big")
        else:
            header = bytes([0x80 | opcode, 127]) + length.to_bytes(8, "big")
        self.wfile.write(header + payload)
        self.wfile.flush()

    def do_GET(self):
        if self.path == "/ws":
            assert self.headers.get("Sec-WebSocket-Key") == "dGhlIHNhbXBsZSBub25jZQ=="
            self.send_response(101, "Switching Protocols")
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")
            self.end_headers()
            self.close_connection = True
            self.send_frame(1, b'{"type":"hub.auth.accepted","padding":"' + b'x' * 130 + b'"}')
            self.send_frame(1, b'{"type":"hub.ping"}')
            assert len(self.rfile.read(8)) == 8
            self.send_frame(1, b'{"type":"hub.pong.accepted"}')
            assert flush_writer(self.wfile) is None
            return
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")
        self.wfile.flush()


def main():
    with open("flush-input.bin", "rb") as f:
        assert flush_writer(f) is None
    try:
        flush_writer(123)
        assert False
    except AttributeError:
        pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    print(server.server_address[1], flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
