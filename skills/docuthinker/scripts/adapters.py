"""Bounded HTTP adapters for existing DocuThinker and MinerU services."""

import errno
import http.client
import json
import os
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from html.parser import HTMLParser
from pathlib import Path

from storage import SkillError, encode

MAX_FILE = 50 * 1024 * 1024


class ServiceError(SkillError):
    """Safe network diagnostics without response bodies, tokens or exception text."""

    def __init__(self, message, code, **details):
        super().__init__(message)
        self.diagnostic = {"code": code, **details}


def network_failure(exc):
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    number = getattr(reason, "errno", None)
    if isinstance(reason, (TimeoutError, socket.timeout)) or number in {
        errno.ETIMEDOUT,
        10060,
    }:
        return (
            "TIMEOUT",
            "Service request timed out; check service logs before retrying the upload",
        )
    if isinstance(reason, ConnectionRefusedError) or number in {
        errno.ECONNREFUSED,
        10061,
    }:
        return (
            "CONNECTION_REFUSED",
            "Connection refused; check that the API is running at the configured address and port",
        )
    if isinstance(reason, socket.gaierror):
        return (
            "DNS_ERROR",
            "Service hostname could not be resolved; check the hostname from the machine running this command",
        )
    if isinstance(reason, ssl.SSLCertVerificationError):
        return (
            "TLS_CERTIFICATE_ERROR",
            "Service certificate verification failed; check the hostname and trusted certificate",
        )
    if isinstance(reason, ssl.SSLError):
        return (
            "TLS_ERROR",
            "TLS connection failed; check the service HTTPS configuration",
        )
    if isinstance(
        reason, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)
    ):
        return (
            "CONNECTION_INTERRUPTED",
            "Service connection was interrupted; check for a service crash or restart",
        )
    if number in {errno.ENETUNREACH, errno.EHOSTUNREACH, 10051, 10065}:
        return (
            "NETWORK_UNREACHABLE",
            "Service network or host is unreachable; check routing from the machine running this command",
        )
    if isinstance(reason, http.client.HTTPException):
        return (
            "INVALID_HTTP_RESPONSE",
            "Service returned an incomplete or invalid HTTP response; check service logs",
        )
    return (
        "NETWORK_ERROR",
        "Service network request failed; check the endpoint and service logs",
    )


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never replay credentials or document content to a redirect target.
        return None


def endpoint(base):
    parsed = urllib.parse.urlsplit(base)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise SkillError(
            "Use an HTTP(S) service base URL without credentials, query or fragment"
        )
    if parsed.scheme == "http" and parsed.hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
        "host.docker.internal",
    }:
        raise SkillError("Non-local service connections require HTTPS")
    return base.rstrip("/")


def request(
    base, path, method="GET", payload=None, token=None, content_type=None, timeout=60
):
    base = endpoint(base)
    data = (
        payload
        if isinstance(payload, bytes)
        else encode(payload).encode()
        if payload is not None
        else None
    )
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = content_type or "application/json"
    if token:
        if "\n" in token or "\r" in token:
            raise SkillError("Invalid session token")
        headers["Authorization"] = "Bearer " + token
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    started = time.monotonic()

    def failure(message, code, **details):
        return ServiceError(
            message,
            code,
            elapsed_seconds=round(time.monotonic() - started, 3),
            timeout_seconds=timeout,
            **details,
        )

    try:
        with opener.open(
            urllib.request.Request(
                base + path, data=data, headers=headers, method=method
            ),
            timeout=timeout,
        ) as response:
            raw = response.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            raise SkillError("Response exceeds 50 MiB")
        return json.loads(raw)
    except urllib.error.HTTPError as exc:
        raise failure(
            f"Service HTTP {exc.code}; check the API route, request parameters, access and service logs",
            "HTTP_ERROR",
            http_status=exc.code,
        ) from None
    except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
        code, message = network_failure(exc)
        raise failure(message, code) from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise failure("Service returned invalid JSON", "INVALID_JSON") from None


def mineru_check(base):
    """Check the configured API without uploading a document or starting a job."""
    spec = request(base, "/openapi.json", timeout=10)
    paths = spec.get("paths", {}) if isinstance(spec, dict) else {}
    route = paths.get("/file_parse", {}) if isinstance(paths, dict) else {}
    if not isinstance(route, dict) or not isinstance(route.get("post"), dict):
        raise ServiceError(
            "Service is reachable, but OpenAPI does not advertise POST /file_parse; confirm the compatible MinerU API endpoint",
            "MINERU_ROUTE_MISSING",
            reachable=True,
            file_parse_post=False,
        )
    return {
        "reachable": True,
        "file_parse_post": True,
        "pdf_parse_tested": False,
        "notice": "API route found. This does not validate model files, pipeline availability or PDF parsing.",
    }


def file_bytes(path):
    path = Path(path).expanduser()
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_FILE:
        raise SkillError("Input must be a nonempty file of at most 50 MiB")
    return path.read_bytes()


def multipart(raw, fields, file_field="files"):
    boundary = "docuthinker-" + uuid.uuid4().hex
    body = bytearray()
    for key, value in fields.items():
        body.extend(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
        )
    body.extend(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="document.pdf"\r\nContent-Type: application/pdf\r\n\r\n'.encode()
    )
    body.extend(raw)
    body.extend(f"\r\n--{boundary}--\r\n".encode())
    return bytes(body), "multipart/form-data; boundary=" + boundary


class TableText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in {"td", "th"}:
            self.parts.append(" | ")
        elif tag == "tr":
            self.parts.append("\n")


def mineru_pages(payload):
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, dict) or len(results) != 1:
        raise SkillError(
            "MinerU /file_parse must return exactly one document in results"
        )
    data = next(iter(results.values()))
    if not isinstance(data, dict):
        raise SkillError("Malformed MinerU document")
    blocks = data.get("content_list") or []
    if isinstance(blocks, str):
        try:
            blocks = json.loads(blocks)
        except ValueError:
            raise SkillError("MinerU content_list is not valid JSON") from None
    if not isinstance(blocks, list) or not all(isinstance(b, dict) for b in blocks):
        raise SkillError("MinerU content_list must be an array of blocks")
    grouped = {}
    for block in blocks:
        if block.get("type") in {"header", "footer", "page_number"}:
            continue
        idx = block.get("page_idx")
        page = idx + 1 if type(idx) is int and idx >= 0 else 0
        parts = []
        for key in (
            "text",
            "list_items",
            "image_caption",
            "image_footnote",
            "table_caption",
            "table_body",
            "table_footnote",
            "chart_caption",
            "code_body",
            "code_caption",
            "content",
        ):
            value = block.get(key)
            for item in value if isinstance(value, list) else [value]:
                if not isinstance(item, str) or not item.strip():
                    continue
                if key == "table_body":
                    parser = TableText()
                    parser.feed(item)
                    item = "".join(parser.parts)
                parts.append(item)
        if parts:
            grouped.setdefault(page, []).extend(parts)
    if grouped:
        return [
            {"page": p, "text": "\n\n".join(parts)}
            for p, parts in sorted(grouped.items())
        ]
    md = data.get("md_content")
    if isinstance(md, str) and md.strip():
        return [{"page": 0, "text": md}]
    raise SkillError(
        "MinerU returned no indexable text; inspect OCR and image contents"
    )


def read_pages(path, mineru_url=None):
    raw = file_bytes(path)
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        if b"%PDF-" not in raw[:1024]:
            raise SkillError("Invalid PDF header")
        if not mineru_url:
            raise SkillError(
                "PDF needs --mineru-url pointing to the existing API (usually port 8000), or export page JSON first"
            )
        body, content_type = multipart(
            raw,
            {
                "backend": "pipeline",
                "parse_method": "auto",
                "lang_list": "ch",
                "return_md": "true",
                "return_images": "false",
                "return_content_list": "true",
                "response_format_zip": "false",
            },
        )
        return mineru_pages(
            request(
                mineru_url,
                "/file_parse",
                "POST",
                body,
                content_type=content_type,
                timeout=1800,
            )
        )
    if suffix not in {".md", ".txt", ".json"}:
        raise SkillError(
            "Use UTF-8 .md/.txt, page JSON, MinerU JSON, or PDF with MinerU"
        )
    try:
        text = raw.decode("utf-8-sig")
        if suffix != ".json":
            return [{"page": 0, "text": text}]
        data = json.loads(text)
    except (UnicodeDecodeError, ValueError):
        raise SkillError("Input is not valid UTF-8 text/JSON") from None
    if isinstance(data, dict) and "results" in data:
        return mineru_pages(data)
    if isinstance(data, dict) and isinstance(data.get("pages"), list):
        return data["pages"]
    raise SkillError('Page JSON must have {"pages":[{"page":1,"text":"..."}]}')


def platform(
    action,
    *,
    base=None,
    kb=None,
    question=None,
    doc=None,
    payload=None,
    path=None,
    session_token=None,
):
    base = base or os.environ.get("DOCUTHINKER_URL", "http://127.0.0.1:8020")
    token = os.environ.get("DOCUTHINKER_TOKEN") or session_token
    if action != "health" and not token:
        raise SkillError(
            "Set DOCUTHINKER_TOKEN in the terminal environment, never in the prompt"
        )
    if kb and not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", kb):
        raise SkillError("Invalid platform knowledge base ID")
    if doc and not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", doc):
        raise SkillError("Invalid platform document ID")
    if (
        action in {"catalog", "search", "ask", "intent", "documents", "upload"}
        and not kb
    ):
        raise SkillError("This platform action requires --kb")
    if action in {"document", "propose"} and not doc:
        raise SkillError("This platform action requires --doc")
    if action in {"search", "ask", "intent"}:
        if not question or len(question) > 2000:
            raise SkillError("Supply --question with at most 2000 characters")
        body = {
            "question": question,
            "mode": "search" if action == "search" else "chat",
            "planner": "manual" if action == "search" else "auto",
            "filters": payload or {},
        }
        route = "intent" if action == "intent" else "ask"
        return request(base, f"/api/kbs/{kb}/{route}", "POST", body, token, timeout=180)
    if action == "upload":
        raw = file_bytes(path)
        if b"%PDF-" not in raw[:1024]:
            raise SkillError("Platform upload requires a PDF")
        body, content_type = multipart(raw, {}, file_field="file")
        return request(
            base, f"/api/kbs/{kb}/documents", "POST", body, token, content_type, 180
        )
    if action == "propose":
        return request(
            base,
            f"/api/documents/{doc}/metadata/propose",
            "POST",
            {"method": "llm"},
            token,
            timeout=180,
        )
    routes = {
        "health": "/health",
        "kbs": "/api/kbs",
        "schema": "/api/metadata/schema",
        "catalog": f"/api/kbs/{kb}/metadata",
        "documents": f"/api/kbs/{kb}/documents",
        "document": f"/api/documents/{doc}",
    }
    if action not in routes:
        raise SkillError("Unknown platform action")
    return request(base, routes[action], token=token)
