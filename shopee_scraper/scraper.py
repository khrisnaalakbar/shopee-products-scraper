"""Resume orchestration and product fetching."""

from __future__ import annotations

import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from .catalog import collect_items
from .errors import ScrapeError, SessionExpired
from .products import fetch_product, validate_records
from .session import make_session
from .storage import (
    append_jsonl,
    load_existing,
    record_key,
    write_json_atomic,
)

ProgressCallback = Callable[[int, int], None]


def fetch_missing(
    creds: dict[str, Any],
    items: list[dict[str, Any]],
    workers: int,
    progress_path: Path | None = None,
    failed_path: Path | None = None,
    total: int | None = None,
    item_delay: tuple[float, float] = (1, 2),
    progress_callback: ProgressCallback | None = None,
) -> list[dict[str, Any]]:
    new_records: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    lock = threading.Lock()
    done = 0
    total = total or len(items)

    def work(item: dict[str, Any]) -> dict[str, Any]:
        time.sleep(random.uniform(*item_delay))
        return fetch_product(creds, item)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        future_map = {executor.submit(work, item): item for item in items}
        for fut in as_completed(future_map):
            item = future_map[fut]
            try:
                record = fut.result()
            except SessionExpired:
                raise
            except Exception as exc:
                key = record_key(item)
                with lock:
                    if failed_path is not None:
                        append_jsonl(failed_path, {
                            "type": "failed",
                            "key": key,
                            "error": str(exc),
                            "itemid": item.get("itemid"),
                        })
                    errors.append(f"{key}: {exc}")
                continue

            with lock:
                key = record_key(record)
                if progress_path is not None:
                    append_jsonl(progress_path, {"type": "product", "key": key, "record": record})
                new_records[key] = record
                done += 1
                if progress_callback is not None:
                    progress_callback(done, total)
                elif done % 25 == 0 or done == total:
                    print(f"Scraping... {done}/{total}", flush=True)

    if errors:
        target = failed_path or Path("test")
        raise ScrapeError(
            f"{len(errors)} produk gagal; detail di {target}. "
            "Progres berhasil sudah tersimpan; jalankan ulang untuk melanjutkan."
        )

    return list(new_records.values())


def scrape_full(
    creds: dict[str, Any],
    username: str,
    out_dir: Path,
    workers: int,
    refresh: bool,
    max_items: int = 0,
    page_delay: tuple[float, float] = (2, 3),
    item_delay: tuple[float, float] = (1, 2),
    progress_callback: ProgressCallback | None = None,
) -> int:
    out_path = out_dir / f"{username}.json"
    progress_path = out_dir / f"{username}.progress.jsonl"
    failed_path = out_dir / f"{username}.failed.jsonl"

    list_session = make_session(creds)
    items, total_api = collect_items(
        list_session, username, max_items=max_items, page_delay=page_delay
    )
    if not items:
        raise ScrapeError("tidak ada produk yang ditemukan")

    if max_items:
        # Test mode: never overwrite the final file or shared progress.
        records = fetch_missing(
            creds,
            items,
            workers,
            progress_path=None,
            failed_path=None,
            total=len(items),
            item_delay=item_delay,
            progress_callback=progress_callback,
        )
        validate_records(records)
        test_path = out_dir / f"{username}.test.json"
        write_json_atomic(test_path, records, backup=False)
        return len(records)

    if len(items) != total_api:
        raise ScrapeError(
            f"inventaris tidak konsisten: {len(items)} item unik vs total API {total_api}"
        )

    if refresh:
        stamp = time.strftime("%Y%m%d%H%M%S")
        if out_path.exists():
            out_path.replace(out_path.with_name(f"{out_path.name}.{stamp}.old"))
        for path in (progress_path, failed_path):
            if path.exists():
                path.replace(path.with_name(f"{path.name}.{stamp}"))
        done: dict[str, dict[str, Any]] = {}
    else:
        done = load_existing(out_path, progress_path)

    current_keys = {record_key(item) for item in items}
    missing = [item for item in items if record_key(item) not in done]
    if not missing:
        records_dict = {k: v for k, v in done.items() if k in current_keys}
        if len(records_dict) != total_api:
            raise ScrapeError(
                f"final tidak lengkap: {len(records_dict)} item vs total API {total_api}"
            )
        records = list(records_dict.values())
        validate_records(records)
        if not out_path.exists() or len(done) != len(records_dict):
            write_json_atomic(out_path, records, backup=True)
        return len(records)

    new_records = fetch_missing(
        creds,
        missing,
        workers,
        progress_path=progress_path,
        failed_path=failed_path,
        total=len(items),
        item_delay=item_delay,
        progress_callback=progress_callback,
    )

    merged = {k: v for k, v in done.items() if k in current_keys}
    for record in new_records:
        merged[record_key(record)] = record
    if len(merged) != total_api:
        raise ScrapeError(
            f"jumlah final tidak cocok: {len(merged)} vs total API {total_api}"
        )
    records = list(merged.values())

    validate_records(records)
    write_json_atomic(out_path, records, backup=True)
    return len(records)