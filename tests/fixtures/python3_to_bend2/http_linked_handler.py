from http.server import BaseHTTPRequestHandler
from http_linked_server import AdmissionServer

class Server(AdmissionServer):
    def __init__(self, address, handler):
        super().__init__(address, handler, 1)

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def setup(self):
        super().setup()
        self.ready = True
    def handle_one_request(self):
        assert self.ready and self.server.started
        assert self.server.active[id(self.request)]
        self.parsed = False
        return super().handle_one_request()
    def parse_request(self):
        ok = super().parse_request()
        self.parsed = ok
        return ok
    def do_GET(self):
        assert self.parsed and self.server.live == 1
        body = b"linked"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def finish(self):
        assert self.server.active[id(self.request)]
        super().finish()

def main():
    server = Server(("127.0.0.1", 0), Handler)
    print(server.server_address[1], flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
