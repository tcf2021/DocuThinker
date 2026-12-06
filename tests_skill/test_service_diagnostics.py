"""Network failure diagnostics and a read-only MinerU preflight, without models."""

import contextlib
import errno
import http.client
import io
import json
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/docuthinker/scripts"
sys.path.insert(0, str(SCRIPTS))

import adapters  # noqa: E402 - import the standalone, installable helper
import docuthinker  # noqa: E402
from storage import Store  # noqa: E402


class ServiceDiagnosticsTest(unittest.TestCase):
    def cli(self, workspace, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = docuthinker.main(["--workspace", str(workspace), *args])
        return code, json.loads(stream.getvalue())

    def test_preflight_uses_only_get_and_does_not_create_workspace(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                seen.append(
                    (self.command, self.path, self.headers.get("Authorization"))
                )
                raw = b'{"paths":{"/file_parse":{"post":{}}}}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                workspace = Path(td) / "must-not-be-created"
                result = subprocess.run(
                    [
                        sys.executable,
                        "-S",
                        str(SCRIPTS / "docuthinker.py"),
                        "--workspace",
                        str(workspace),
                        "mineru-check",
                        "--mineru-url",
                        f"http://127.0.0.1:{server.server_port}",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                output = json.loads(result.stdout)
                self.assertTrue(output["result"]["file_parse_post"])
                self.assertFalse(output["result"]["pdf_parse_tested"])
                self.assertFalse(workspace.exists())
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
        self.assertEqual(seen, [("GET", "/openapi.json", None)])

    def test_reachable_wrong_api_is_not_reported_as_compatible(self):
        for spec in ({}, [], {"paths": []}, {"paths": {"/file_parse": {"get": {}}}}):
            with (
                self.subTest(spec=spec),
                patch.object(adapters, "request", return_value=spec),
            ):
                with self.assertRaises(adapters.ServiceError) as caught:
                    adapters.mineru_check("http://127.0.0.1:8000")
                self.assertEqual(
                    caught.exception.diagnostic["code"], "MINERU_ROUTE_MISSING"
                )
                self.assertTrue(caught.exception.diagnostic["reachable"])

    def test_refused_connection_is_distinct_and_does_not_create_workspace(self):
        # A bound, non-listening socket keeps the port reserved while refusing TCP.
        with socket.socket() as sock, tempfile.TemporaryDirectory() as td:
            sock.bind(("127.0.0.1", 0))
            workspace = Path(td) / "unused"
            code, output = self.cli(
                workspace,
                "mineru-check",
                "--mineru-url",
                f"http://127.0.0.1:{sock.getsockname()[1]}",
            )
            self.assertEqual(code, 2)
            self.assertEqual(output["diagnostic"]["code"], "CONNECTION_REFUSED")
            self.assertEqual(output["diagnostic"]["timeout_seconds"], 10)
            self.assertGreaterEqual(output["diagnostic"]["elapsed_seconds"], 0)
            self.assertFalse(workspace.exists())

    def test_failures_are_typed_without_leaking_exception_text(self):
        private = "private-document-or-token"
        cases = [
            (TimeoutError(private), "TIMEOUT"),
            (ConnectionRefusedError(errno.ECONNREFUSED, private), "CONNECTION_REFUSED"),
            (socket.gaierror(socket.EAI_NONAME, private), "DNS_ERROR"),
            (ssl.SSLCertVerificationError(1, private), "TLS_CERTIFICATE_ERROR"),
            (ssl.SSLError(1, private), "TLS_ERROR"),
            (ConnectionResetError(errno.ECONNRESET, private), "CONNECTION_INTERRUPTED"),
            (OSError(errno.EHOSTUNREACH, private), "NETWORK_UNREACHABLE"),
            (OSError(errno.EACCES, private), "NETWORK_ERROR"),
            (
                http.client.IncompleteRead(private.encode(), 100),
                "INVALID_HTTP_RESPONSE",
            ),
        ]
        for error, expected in cases:
            for exc in (error, urllib.error.URLError(error)):
                with (
                    self.subTest(error=type(exc).__name__, expected=expected),
                    patch.object(adapters.urllib.request, "build_opener") as opener,
                ):
                    opener.return_value.open.side_effect = exc
                    with self.assertRaises(adapters.ServiceError) as caught:
                        adapters.request(
                            "http://127.0.0.1:8000",
                            "/file_parse",
                            token=private,
                            timeout=1800,
                        )
                    output = str(caught.exception) + json.dumps(
                        caught.exception.diagnostic
                    )
                    self.assertNotIn(private, output)
                    self.assertEqual(caught.exception.diagnostic["code"], expected)
                    self.assertEqual(
                        caught.exception.diagnostic["timeout_seconds"], 1800
                    )
                    self.assertEqual(opener.return_value.open.call_count, 1)

    def test_read_timeout_and_http_status_remain_distinct(self):
        with patch.object(adapters.urllib.request, "build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.side_effect = TimeoutError()
            with self.assertRaises(adapters.ServiceError) as caught:
                adapters.request("http://127.0.0.1:8000", "/openapi.json", timeout=10)
            self.assertEqual(caught.exception.diagnostic["code"], "TIMEOUT")
        with patch.object(adapters.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = urllib.error.HTTPError(
                "https://secret.example/path",
                503,
                "private server detail",
                {},
                io.BytesIO(b"private body"),
            )
            with self.assertRaises(adapters.ServiceError) as caught:
                adapters.request("http://127.0.0.1:8000", "/openapi.json")
            self.assertEqual(caught.exception.diagnostic["http_status"], 503)
            self.assertEqual(caught.exception.diagnostic["code"], "HTTP_ERROR")
            self.assertNotIn("private", str(caught.exception))

    def test_invalid_json_has_its_own_diagnostic(self):
        for raw in (b"<html>private page</html>", b"\xff"):
            with patch.object(adapters.urllib.request, "build_opener") as opener:
                opener.return_value.open.return_value = io.BytesIO(raw)
                with self.assertRaises(adapters.ServiceError) as caught:
                    adapters.request("http://127.0.0.1:8000", "/openapi.json")
                self.assertEqual(caught.exception.diagnostic["code"], "INVALID_JSON")

    def test_failed_pdf_upload_does_not_insert_document_or_retry(self):
        with tempfile.TemporaryDirectory() as td:
            workspace = Path(td) / "data"
            pdf = Path(td) / "source.pdf"
            pdf.write_bytes(b"%PDF-1.7 test")
            self.assertEqual(self.cli(workspace, "init", "--kb", "equipment")[0], 0)
            with patch.object(adapters.urllib.request, "build_opener") as opener:
                opener.return_value.open.side_effect = urllib.error.URLError(
                    ConnectionRefusedError()
                )
                code, output = self.cli(
                    workspace,
                    "ingest",
                    str(pdf),
                    "--kb",
                    "equipment",
                    "--mineru-url",
                    "http://127.0.0.1:8000",
                )
                self.assertEqual(code, 2)
                self.assertEqual(output["diagnostic"]["code"], "CONNECTION_REFUSED")
                self.assertEqual(output["diagnostic"]["timeout_seconds"], 1800)
                self.assertEqual(opener.return_value.open.call_count, 1)
            store = Store(workspace)
            try:
                self.assertEqual(store.documents("equipment"), [])
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
