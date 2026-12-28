"""Session storage and validation against the product-list endpoint."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import requests

from .config import LIST_URL, SESSION_TIMEOUT
from .curl import clean_headers
from .errors import CurlError


def make_session(creds: dict[str, Any]) -> requests.Session:
    s = requests.Session()
    headers = dict(creds.get("headers") or {})
    if creds.get("cookie"):
        headers["Cookie"] = creds["cookie"]
    s.headers.update(clean_headers(headers))
    return s


def replay_curl(creds: dict[str, Any]) -> requests.Response:
    s = make_session(creds)
    kwargs: dict[str, Any] = {
        "timeout": SESSION_TIMEOUT,
        "allow_redirects": True,
    }
    if creds.get("body") is not None:
        kwargs["data"] = creds["body"]
    return s.request(creds["method"], creds["url"], **kwargs)


def validate_curl(creds: dict[str, Any]) -> None:
    try:
        r = replay_curl(creds)
    except requests.RequestException as exc:
        raise CurlError(f"koneksi gagal: {exc}") from exc

    if r.status_code in (401, 403, 304):
        raise CurlError(f"HTTP {r.status_code}")
    if r.status_code != 200:
        raise CurlError(f"HTTP {r.status_code}")

    try:
        j = r.json()
    except ValueError:
        return
    if isinstance(j, dict) and j.get("error") not in (None, 0):
        raise CurlError(f"API error {j.get('error')} {j.get('error_msg', '')}".strip())


def load_session(path: Path) -> dict[str, Any] | None:
    try:
        creds = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(creds, dict):
        return None
    if not creds.get("url") or not isinstance(creds.get("headers"), dict):
        return None
    return creds


def save_session(path: Path, creds: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(creds, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def remove_session(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass


def check_session(
    creds: dict[str, Any],
    username: str,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Return (ok, reason, data). reason is 'ok', 'cookie', or 'link'.

    Use the product-list endpoint, not only the shop-base endpoint: the list
    request is what scraping actually needs, and its headers/signature may be
    scoped differently.
    """
    s = make_session(creds)
    body = {
        "username": username,
        "limit": 1,
        "offset": 0,
        "by": "latest",
        "order": "desc",
    }
    try:
        r = s.post(
            LIST_URL,
            headers=creds.get("headers") or {},
            data=json.dumps(body),
            timeout=SESSION_TIMEOUT,
        )
    except requests.RequestException:
        return False, "request", None

    if r.status_code in (401, 403) or "90309999" in r.text[:1000]:
        return False, "cookie", None
    if r.status_code != 200:
        return False, "request", None

    try:
        j = r.json()
    except ValueError:
        return False, "request", None

    err = j.get("error")
    if err == 0:
        return True, "ok", j.get("data") or {}
    if err == 90309999:
        return False, "cookie", None
    return False, "link", None