"""Atomic JSON/JSONL storage and resume indexes."""

from __future__ import annotations

import json
import os
import shutil
import threading
from pathlib import Path
from typing import Any

from .errors import ScrapeError


JSONL_LOCK = threading.Lock()


def record_key(record: dict[str, Any]) -> str:
    return f"{record.get('shopid')}.{record.get('itemid')}"


def fsync_file(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def append_jsonl(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(obj, ensure_ascii=False) + "\n"
    with JSONL_LOCK:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())


def load_jsonl_products(path: Path) -> dict[str, dict[str, Any]]:
    done: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return done
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                # A crash can leave a partial last line; skip it.
                continue
            if obj.get("type") == "product" and isinstance(obj.get("record"), dict):
                rec = obj["record"]
                done[obj.get("key") or record_key(rec)] = rec
    return done


def load_existing(final_path: Path, progress_path: Path) -> dict[str, dict[str, Any]]:
    done: dict[str, dict[str, Any]] = {}
    if final_path.exists():
        try:
            data = json.loads(final_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ScrapeError(f"final JSON tidak valid: {final_path}: {exc}") from exc
        if not isinstance(data, list):
            raise ScrapeError(f"final JSON bukan daftar produk: {final_path}")
        for rec in data:
            if isinstance(rec, dict) and rec.get("shopid") is not None and rec.get("itemid") is not None:
                done[record_key(rec)] = rec

    # Progress is authoritative for the latest successful items.
    done.update(load_jsonl_products(progress_path))
    return done


def write_json_atomic(path: Path, records: list[dict[str, Any]], backup: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(records, fh, ensure_ascii=False, indent=1)
        fh.flush()
        os.fsync(fh.fileno())

    if backup and path.exists():
        bak = path.with_name(path.name + ".bak")
        shutil.copy2(path, bak)

    os.replace(tmp, path)
    fsync_file(path)