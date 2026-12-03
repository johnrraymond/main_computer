from http.server import ThreadingHTTPServer

class AdmissionServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, handler, limit):
        super().__init__(address, handler)
        self.limit = limit
        self.live = 0
        self.active = {}
        self.started = False
    def process_request(self, request, client_address):
        if self.live >= self.limit:
            self.shutdown_request(request)
            return
        self.live += 1
        self.active[id(request)] = True
        super().process_request(request, client_address)
    def process_request_thread(self, request, client_address):
        try:
            assert self.active[id(request)]
            super().process_request_thread(request, client_address)
        finally:
            self.active.pop(id(request))
            self.live -= 1
    def serve_forever(self, poll_interval=0.5):
        self.started = True
        return super().serve_forever(poll_interval=poll_interval)
