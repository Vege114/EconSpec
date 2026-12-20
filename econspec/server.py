"""Small loopback-only server for the bundled lab. No model or result is persisted."""

from __future__ import annotations

import webbrowser
from functools import lru_cache
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .api import call_tool, tool_definitions
from .jsonio import MAX_INPUT, decode_json, encode_json
from .model import SpecError
from .resources import bundled_dir

_STATIC = Path(__file__).resolve().parent / "static"
_ASSETS = {
    "/ask": (_STATIC / "ask.html", "text/html"),
    "/ask.js": (_STATIC / "ask.js", "text/javascript"),
    "/ask.css": (_STATIC / "ask.css", "text/css"),
    "/paths": (_STATIC / "paths.html", "text/html"),
    "/paths.js": (_STATIC / "paths.js", "text/javascript"),
    "/paths.css": (_STATIC / "paths.css", "text/css"),
    "/boxes": (_STATIC / "boxes.html", "text/html"),
    "/boxes.js": (_STATIC / "boxes.js", "text/javascript"),
    "/boxes.css": (_STATIC / "boxes.css", "text/css"),
    "/library": (_STATIC / "library.html", "text/html"),
    "/library.js": (_STATIC / "library.js", "text/javascript"),
    "/library.css": (_STATIC / "library.css", "text/css"),
    "/models": (_STATIC / "models.html", "text/html"),
    "/models.css": (_STATIC / "models.css", "text/css"),
    "/models.js": (_STATIC / "models.js", "text/javascript"),
    **{
        f"/{name}.json": (bundled_dir("examples") / f"{name}.json", "application/json")
        for name in (
            "ramsey",
            "knowledge_growth",
            "generations",
            "policy_box",
            "varieties",
            "production_network",
            "factor_trade",
            "compute_trade",
            "economic_system",
        )
    },
    "/lab.js": (_STATIC / "lab.js", "text/javascript"),
    "/income_financing.json": (
        bundled_dir("examples") / "income_financing.json",
        "application/json",
    ),
    "/finance": (_STATIC / "finance.html", "text/html"),
    "/finance.js": (_STATIC / "finance.js", "text/javascript"),
    "/finance.css": (_STATIC / "finance.css", "text/css"),
    "/policies": (_STATIC / "policies.html", "text/html"),
    "/policies.js": (_STATIC / "policies.js", "text/javascript"),
    "/policies.css": (_STATIC / "policies.css", "text/css"),
    "/policy_portfolio.json": (
        bundled_dir("examples") / "policy_portfolio.json",
        "application/json",
    ),
    "/households.json": (bundled_dir("examples") / "households.json", "application/json"),
    "/choose": (_STATIC / "choose.html", "text/html"),
    "/choose.js": (_STATIC / "choose.js", "text/javascript"),
    "/choose.css": (_STATIC / "choose.css", "text/css"),
    "/regions": (_STATIC / "regions.html", "text/html"),
    "/regions.js": (_STATIC / "regions.js", "text/javascript"),
    "/regions.css": (_STATIC / "regions.css", "text/css"),
    "/policy_regions.json": (bundled_dir("examples") / "policy_regions.json", "application/json"),
    "/budget_choice.json": (bundled_dir("examples") / "budget_choice.json", "application/json"),
    "/research": (_STATIC / "research.html", "text/html"),
    "/research.js": (_STATIC / "research.js", "text/javascript"),
    "/research.css": (_STATIC / "research.css", "text/css"),
    "/data-compute": (_STATIC / "paper.html", "text/html"),
    "/paper.js": (_STATIC / "paper.js", "text/javascript"),
    "/paper.css": (_STATIC / "paper.css", "text/css"),
    "/data_compute.json": (bundled_dir("examples") / "data_compute.json", "application/json"),
    "/DataCompute.lean": (bundled_dir("formal") / "DataCompute.lean", "text/plain"),
    "/": (_STATIC / "index.html", "text/html"),
    "/app.js": (_STATIC / "app.js", "text/javascript"),
    "/charts.js": (_STATIC / "charts.js", "text/javascript"),
    "/styles.css": (_STATIC / "styles.css", "text/css"),
    "/mark.svg": (_STATIC / "mark.svg", "image/svg+xml"),
    "/three_goods.json": (bundled_dir("examples") / "three_goods.json", "application/json"),
    "/EconSpec.lean": (bundled_dir("formal") / "EconSpec.lean", "text/plain"),
}


PAGES = tuple(
    path[1:] for path, (_, mime) in _ASSETS.items() if mime == "text/html" and path != "/"
)


@lru_cache(maxsize=1)
def _paper() -> bytes:
    """Only fixed, public example inputs are cached. Experiments remain stateless."""
    from .report import lab_data

    return encode_json(lab_data()).encode("utf-8")


class _Handler(BaseHTTPRequestHandler):
    server_version = "EconSpec"
    timeout = 15

    def _send(self, status: int, data: bytes, mime: str) -> None:
        self.send_response(status)
        if mime == "application/zip":
            self.send_header("Content-Type", mime)
            self.send_header("Content-Disposition", 'attachment; filename="econspec-study.zip"')
        else:
            self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'none'",
        )
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass  # A slider update can cancel an earlier request.

    def _json(self, result: object, status: int = 200) -> None:
        self._send(
            status, encode_json(result).encode("utf-8", "backslashreplace"), "application/json"
        )

    def _local(self) -> bool:
        port = self.server.server_address[1]
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}") or (
            origin and origin != f"http://{host}"
        ):
            self._json({"error": {"code": "local_only"}}, 403)
            return False
        return True

    def do_GET(self) -> None:
        if not self._local():
            return
        path = urlsplit(self.path).path
        if path == "/api/tools":
            self._json(tool_definitions())
        elif path == "/paper.json":
            self._send(200, _paper(), "application/json")
        elif path in _ASSETS:
            file, mime = _ASSETS[path]
            self._send(200, file.read_bytes(), mime)
        else:
            self._json({"error": {"code": "not_found"}}, 404)

    def do_POST(self) -> None:
        if not self._local():
            return
        if not self.path.startswith("/api/"):
            self._json({"error": {"code": "not_found"}}, 404)
            return
        if self.headers.get_content_type() != "application/json":
            self._json({"error": {"code": "expected_json"}}, HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_INPUT or "Transfer-Encoding" in self.headers:
            self._json(
                {"error": {"code": "invalid_body_size"}}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE
            )
            return
        try:
            args = decode_json(self.rfile.read(length))
            if self.path == "/api/study.zip":
                from .research_report import study_zip

                self._send(200, study_zip(args), "application/zip")
                return
            self._json(call_tool(self.path.removeprefix("/api/"), args))
        except SpecError as exc:
            self._json({"error": exc.to_dict()}, HTTPStatus.BAD_REQUEST)

    def log_request(self, code="-", size="-") -> None:
        # Traffic can be frequent and operation parameters need not be logged.
        pass


def make_server(port: int = 8765) -> ThreadingHTTPServer:
    if not 0 <= port <= 65535:
        raise SpecError("invalid_port", "port", "Use a port between 0 and 65535.")
    return ThreadingHTTPServer(("127.0.0.1", port), _Handler)


def serve(port: int, *, open_browser: bool = False, page: str = "") -> None:
    if page != "" and page not in PAGES:
        raise SpecError("invalid_page", "page", "Select a bundled lab page.")
    with make_server(port) as server:
        url = f"http://127.0.0.1:{server.server_port}/{page}"
        print(f"EconSpec  ·  {url}  ·  Ctrl+C to stop", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
