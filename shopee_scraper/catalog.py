"""Shop catalog listing and pagination."""

from __future__ import annotations

import random
import time
from typing import Any

import requests

from .config import LIST_URL, SESSION_TIMEOUT
from .errors import ScrapeError, SessionExpired


def get_list_page(
    session: requests.Session,
    username: str,
    offset: int,
    limit: int = 50,
) -> dict[str, Any]:
    body = {
        "username": username,
        "limit": limit,
        "offset": offset,
        "by": "latest",
        "order": "desc",
    }
    try:
        r = session.post(LIST_URL, json=body, timeout=SESSION_TIMEOUT)
    except requests.RequestException as exc:
        raise ScrapeError(f"koneksi list gagal: {exc}") from exc

    if r.status_code in (401, 403) or "90309999" in r.text[:1000]:
        raise SessionExpired("list menolak sesi")
    if r.status_code != 200:
        raise ScrapeError(f"list HTTP {r.status_code}")

    try:
        j = r.json()
    except ValueError as exc:
        raise ScrapeError("list response bukan JSON") from exc

    if j.get("error") != 0:
        raise ScrapeError(f"list API error {j.get('error')} {j.get('error_msg', '')}".strip())
    return j.get("data") or {}


def collect_items(
    session: requests.Session,
    username: str,
    max_items: int = 0,
    page_delay: tuple[float, float] = (2, 3),
) -> tuple[list[dict[str, Any]], int]:
    items: dict[str, dict[str, Any]] = {}
    offset = 0
    total_api = 0

    while True:
        data = get_list_page(session, username, offset)
        total_api = int(data.get("total") or 0)
        cards = data.get("item_cards") or []
        if not cards:
            break

        if max_items:
            remaining = max_items - len(items)
            if remaining <= 0:
                break
            cards = cards[:remaining]

        for card in cards:
            item = (card.get("item_card_data") or {}).get("item") or {}
            itemid = item.get("itemid")
            shopid = item.get("shopid")
            if not itemid or not shopid:
                continue
            items[f"{shopid}.{itemid}"] = item

        if max_items and len(items) >= max_items:
            break

        more = data.get("no_more")
        if more is None:
            more = data.get("nomore")
        if more is True or more == 1 or more == "true":
            break
        if offset + len(cards) >= total_api:
            break

        offset += len(cards)
        time.sleep(random.uniform(*page_delay))

    return list(items.values()), total_api or len(items)