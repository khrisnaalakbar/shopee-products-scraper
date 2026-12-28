"""cURL parsing and store-link validation."""

from __future__ import annotations

import re
import shlex
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .errors import CurlError, LinkError


def clean_headers(headers: dict[str, str]) -> dict[str, str]:
    """Remove headers that requests/HTTP clients must manage themselves."""
    out = dict(headers)
    for key in list(out):
        low = key.lower()
        if low in {
            "content-length",
            "host",
            "connection",
            "if-none-match",
            "if-modified-since",
            "upgrade-insecure-requests",
        }:
            out.pop(key, None)
    return out


def parse_curl(text: str) -> dict[str, Any]:
    """Parse the common subset of curl syntax used by Copy as cURL."""
    if not text or not text.strip():
        raise CurlError("cURL kosong")

    # Join backslash line continuations before shlex splits the command.
    text = text.replace("\\\r\n", " ").replace("\\\n", " ")
    try:
        tokens = shlex.split(text, posix=True)
    except ValueError as exc:
        raise CurlError(f"gagal membaca quoting cURL: {exc}") from exc

    if not tokens:
        raise CurlError("cURL kosong")
    if tokens[0] == "curl":
        tokens = tokens[1:]
    if not tokens:
        raise CurlError("URL cURL tidak ditemukan")

    method = "GET"
    method_explicit = False
    url: str | None = None
    headers: dict[str, str] = {}
    cookie: str | None = None
    body: str | None = None

    i = 0
    while i < len(tokens):
        tok = tokens[i]

        if tok in ("-H", "--header"):
            if i + 1 >= len(tokens):
                raise CurlError("header tanpa nilai")
            header = tokens[i + 1]
            name, sep, value = header.partition(":")
            if not sep:
                raise CurlError(f"header tidak valid: {header[:80]}")
            headers[name.strip()] = value.strip()
            i += 2
            continue

        if tok in ("-b", "--cookie"):
            if i + 1 >= len(tokens):
                raise CurlError("cookie tanpa nilai")
            value = tokens[i + 1]
            if value.startswith("@"):
                path = Path(value[1:])
                if not path.exists():
                    raise CurlError(f"file cookie tidak ditemukan: {value}")
                cookie = path.read_text(encoding="utf-8", errors="replace").strip()
            else:
                cookie = value
            i += 2
            continue

        if tok in ("--data-raw", "--data", "-d"):
            if i + 1 >= len(tokens):
                raise CurlError("body tanpa nilai")
            body = tokens[i + 1]
            i += 2
            continue

        if tok in ("-X", "--request"):
            if i + 1 >= len(tokens):
                raise CurlError("metode tanpa nilai")
            method = tokens[i + 1].upper()
            method_explicit = True
            i += 2
            continue

        if tok == "--url":
            if i + 1 >= len(tokens):
                raise CurlError("URL tanpa nilai")
            url = tokens[i + 1]
            i += 2
            continue

        if tok in ("-G", "--get"):
            method = "GET"
            method_explicit = True
            i += 1
            continue

        if tok in ("-A", "--user-agent"):
            if i + 1 >= len(tokens):
                raise CurlError("user-agent tanpa nilai")
            headers["User-Agent"] = tokens[i + 1]
            i += 2
            continue

        if tok in ("-e", "--referer"):
            if i + 1 >= len(tokens):
                raise CurlError("referer tanpa nilai")
            headers["Referer"] = tokens[i + 1]
            i += 2
            continue

        if tok in ("-c", "--cookie-jar", "-o", "--output", "-w", "--write-out",
                   "--max-time", "--connect-timeout", "--retry",
                   "--proxy", "--noproxy"):
            i += 2 if i + 1 < len(tokens) else 1
            continue

        if tok in ("--compressed", "-k", "--insecure", "--verbose", "--silent",
                   "--show-error", "--location", "--fail"):
            i += 1
            continue

        if tok.startswith("-"):
            # Unknown option; skip it and, if it looks value-like, its value.
            i += 1
            if i < len(tokens) and not tokens[i].startswith("-"):
                i += 1
            continue

        if url is None:
            url = tok
        i += 1

    if not url:
        raise CurlError("URL cURL tidak ditemukan")
    if not url.startswith(("http://", "https://")):
        raise CurlError(f"URL bukan http/https: {url[:120]}")

    host = (urlparse(url).hostname or "").lower()
    if host not in {"shopee.co.id", "www.shopee.co.id"}:
        raise CurlError("URL cURL bukan domain Shopee")

    if cookie:
        headers["Cookie"] = cookie

    if body is not None and not method_explicit and method == "GET":
        method = "POST"

    return {
        "method": method,
        "url": url,
        "headers": clean_headers(headers),
        "body": body,
        "cookie": cookie,
        "parsed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def parse_store_link(raw: str) -> str:
    url = (raw or "").strip()
    if not url:
        raise LinkError("link kosong")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    p = urlparse(url)
    host = (p.hostname or "").lower()
    if host not in {"shopee.co.id", "www.shopee.co.id"}:
        raise LinkError("bukan domain Shopee Indonesia")

    path = p.path.strip("/")
    if not path:
        raise LinkError("path toko kosong")

    first = path.split("/", 1)[0]
    if first == "product" or "-i." in first or ".i." in first:
        raise LinkError("link harus halaman toko, bukan halaman produk")

    if not re.fullmatch(r"[A-Za-z0-9._-]+", first):
        raise LinkError("format nama toko tidak valid")

    return first