"""Product detail parsing, record building and validation."""

from __future__ import annotations

import json
import time
from typing import Any

import requests

from .config import IMAGE_CDN, MAX_RETRIES, RETRY_DELAYS, SESSION_TIMEOUT
from .errors import ScrapeError, SessionExpired
from .session import make_session
from .storage import record_key


def parse_key(html: str, key: str) -> Any:
    idx = html.find(f'"{key}":')
    if idx == -1:
        return None
    start = idx + len(f'"{key}":')
    while start < len(html) and html[start] in " \n\r\t":
        start += 1
    try:
        obj, _ = json.JSONDecoder().raw_decode(html[start:])
        return obj
    except Exception:
        return None


def image_urls(ids: list[str] | tuple[str, ...] | None) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for image_id in ids or []:
        if not image_id or image_id in seen:
            continue
        seen.add(image_id)
        out.append(IMAGE_CDN.format(image_id))
    return out


def build_record(item: dict[str, Any], html: str) -> dict[str, Any]:
    models = parse_key(html, "models") or []
    tiers = parse_key(html, "tier_variations") or []
    product_images = parse_key(html, "product_images") or {}
    desc_obj = parse_key(html, "product_description") or {}

    if not models and not product_images and not desc_obj:
        raise ScrapeError("halaman produk tidak mengandung data produk/varian")

    paragraphs = desc_obj.get("paragraph_list") or []
    description = "\n".join(p.get("text") or "" for p in paragraphs if p.get("text"))

    all_ids = product_images.get("images") or item.get("images") or []
    gambar = image_urls(all_ids)
    main_image = gambar[0] if gambar else ""

    variant_images: dict[str, str] = {}
    for v in product_images.get("first_tier_variations") or []:
        name = v.get("name")
        image = v.get("image")
        if name and image:
            variant_images[name] = image

    tier_name = "Standard"
    if tiers and tiers[0].get("name"):
        tier_name = tiers[0]["name"]

    variants: list[dict[str, Any]] = []
    stock_values: list[int] = []

    for model in models or []:
        stock = model.get("stock")
        if isinstance(stock, int):
            stock_values.append(stock)
        name = model.get("name") or "Standard"
        image_id = variant_images.get(name) or (all_ids[0] if all_ids else None)
        variants.append({
            "nama": name,
            "model_id": model.get("model_id") or model.get("modelid"),
            "stok": stock,
            "gambar": [IMAGE_CDN.format(image_id)] if image_id else ([main_image] if main_image else []),
            "tier": tier_name,
        })

    if not variants:
        # Simple item: fallback to one standard variant using list-level data.
        stock = item.get("stock")
        if isinstance(stock, int):
            stock_values.append(stock)
        variants.append({
            "nama": "Standard",
            "model_id": None,
            "stok": stock,
            "gambar": [main_image] if main_image else [],
            "tier": "Standard",
        })

    stok = sum(stock_values) if stock_values else item.get("stock")
    harga = int(item.get("price") or 0) // 100000

    return {
        "shopid": item.get("shopid"),
        "itemid": item.get("itemid"),
        "nama": item.get("name"),
        "harga": harga,
        "deskripsi": description,
        "gambar": gambar,
        "stok": stok,
        "varian": variants,
        "link": f"https://shopee.co.id/product/{item.get('shopid')}/{item.get('itemid')}",
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def fetch_product(
    creds: dict[str, Any],
    item: dict[str, Any],
) -> dict[str, Any]:
    itemid = item["itemid"]
    shopid = item["shopid"]
    url = f"https://shopee.co.id/product/{shopid}/{itemid}"

    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        if attempt:
            time.sleep(RETRY_DELAYS[attempt - 1])

        s = make_session(creds)
        try:
            r = s.get(url, timeout=SESSION_TIMEOUT)
            if r.status_code in (401, 403) or "90309999" in r.text[:1000]:
                raise SessionExpired(f"produk {itemid} menolak sesi")
            if r.status_code != 200:
                last_error = RuntimeError(f"HTTP {r.status_code}")
            else:
                return build_record(item, r.text)
        except SessionExpired:
            raise
        except (requests.RequestException, ScrapeError) as exc:
            last_error = exc

    raise ScrapeError(f"gagal mengambil produk {itemid}: {last_error}")


def validate_records(records: list[dict[str, Any]]) -> None:
    errors: list[str] = []
    for rec in records:
        key = record_key(rec)
        if not str(rec.get("deskripsi") or "").strip():
            errors.append(f"{key}: deskripsi kosong")
        if not rec.get("gambar"):
            errors.append(f"{key}: gambar kosong")
        variants = rec.get("varian") or []
        if not variants:
            errors.append(f"{key}: varian kosong")
            continue

        stocks: list[int] = []
        for variant in variants:
            stock = variant.get("stok")
            if isinstance(stock, int):
                stocks.append(stock)
            else:
                errors.append(f"{key}: stok varian tidak valid ({variant.get('nama')})")
        if variants and len(stocks) == len(variants) and sum(stocks) != rec.get("stok"):
            errors.append(
                f"{key}: stok total {rec.get('stok')} != jumlah varian {sum(stocks)}"
            )

    if errors:
        shown = "; ".join(errors[:8])
        if len(errors) > 8:
            shown += f" (+{len(errors) - 8} lain)"
        raise ScrapeError("data tidak lengkap: " + shown)