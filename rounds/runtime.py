import argparse
import json
from http.server import ThreadingHTTPServer

from correction.review import POLICIES
from rounds.http import RoundService, RoundServiceHandler


class RuntimeHandler(RoundServiceHandler):
    def do_GET(self) -> None:
        if self.path == "/health":
            self._send_json(200, {"status": "ready"})
        else:
            super().do_GET()


def make_runtime_server(service, port):
    class ConfiguredHandler(RuntimeHandler):
        pass

    ConfiguredHandler.service = service
    return ThreadingHTTPServer(("127.0.0.1", port), ConfiguredHandler)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Start the recital HTTP service")
    parser.add_argument("--host", choices=("127.0.0.1",), default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--data-dir", default="./run")
    parser.add_argument("--policy", choices=POLICIES, default="correction_first")
    options = parser.parse_args(argv)
    with make_runtime_server(RoundService(options.data_dir, correction_policy=options.policy),
                             options.port) as server:
        print(json.dumps({"port": server.server_port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
