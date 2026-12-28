"""Command-line entry point and credential resolution."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from .config import (
    DEFAULT_PRODUCTS,
    DEFAULT_SESSION,
    DEFAULT_SPEED,
    SPEED_PROFILES,
)
from .curl import parse_curl, parse_store_link
from .errors import CurlError, LinkError, ScrapeError, SessionExpired
from .scraper import scrape_full
from .session import (
    check_session,
    load_session,
    remove_session,
    save_session,
    validate_curl,
)
from . import ui


def resolve_credentials(
    args: argparse.Namespace,
    slug: str,
    session_path: Path,
) -> tuple[dict[str, Any], dict[str, Any], str] | None:
    """Return (creds, list-data, source) or None when unusable."""
    if args.curl_file:
        try:
            text = Path(args.curl_file).read_text(encoding="utf-8", errors="replace")
            creds = parse_curl(text)
            validate_curl(creds)
        except (CurlError, OSError) as exc:
            ui.error("Gagal. Kuki sesimu salah, ikuti panduan!")
            print(f"Detail: {exc}")
            return None
        ok, reason, data = check_session(creds, slug)
        if not ok:
            if reason == "cookie":
                remove_session(session_path)
                print("Session tidak valid. session.json dihapus. Mulai ulang program.")
            else:
                print("Gagal. Tautan tidak valid, ikuti panduan!")
            return None
        save_session(session_path, creds)
        print(f"Session dari file berhasil diperiksa dan disimpan di {session_path}")
        return creds, data or {}, "curl-file"

    if not args.no_session:
        creds = load_session(session_path)
        if creds is not None:
            ok, reason, data = check_session(creds, slug)
            if ok:
                return creds, data or {}, "session"
            if reason == "cookie":
                remove_session(session_path)
                print("Session lama tidak valid dan dihapus.")
            elif reason == "link":
                print("Gagal. Tautan tidak valid, ikuti panduan!")
                return None
            else:
                print("Session tidak bisa diperiksa (jaringan atau request).")
            print("Tempel cURL baru untuk lanjut.")

    for attempt in range(3):
        try:
            text = ui.prompt_curl()
            creds = parse_curl(text)
            validate_curl(creds)
        except (CurlError, OSError) as exc:
            ui.error("Gagal. Kuki sesimu salah, ikuti panduan!")
            print(f"Detail: {exc}")
            if attempt == 2:
                return None
            continue

        ok, reason, data = check_session(creds, slug)
        if ok:
            save_session(session_path, creds)
            print(f"Session berhasil diperiksa dan disimpan di {session_path}")
            return creds, data or {}, "curl"
        if reason == "cookie":
            remove_session(session_path)
            print("Session tidak valid. session.json dihapus.")
        elif reason == "link":
            print("Gagal. Tautan tidak valid, ikuti panduan!")
            return None
        else:
            print("Gagal memeriksa session. Coba masukkan cURL baru.")
        if attempt == 2:
            return None
    return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Shopee product scraper")
    parser.add_argument("--curl-file", help="baca cURL dari file")
    parser.add_argument("--link", help="link toko Shopee (skip prompt)")
    parser.add_argument("--session", default=DEFAULT_SESSION, help="path file session.json")
    parser.add_argument("--no-session", action="store_true",
                        help="abaikan session.json dan minta cURL baru")
    parser.add_argument("--out-dir", default=DEFAULT_PRODUCTS, help="direktori output")
    parser.add_argument("--max-items", type=int, default=0,
                        help="uji N item (menulis {slug}.test.json, bukan final)")
    parser.add_argument("--workers", type=int, default=None,
                        help="override worker dari profil kecepatan")
    parser.add_argument("--speed", choices=sorted(SPEED_PROFILES), default=None,
                        help="profil kecepatan: low, normal, fast, max")
    parser.add_argument("--refresh", action="store_true",
                        help="abaikan final/progress dan scrape ulang semua")
    return parser


def main() -> int:
    args = build_parser().parse_args()

    if args.max_items < 0:
        ui.error("Gagal. Nilai --max-items tidak valid.")
        return 1
    if args.workers is not None and args.workers < 1:
        ui.error("Gagal. Nilai --workers harus >= 1.")
        return 1

    if args.speed is not None:
        speed_name = args.speed
    elif sys.stdin.isatty() and not args.link and not args.curl_file:
        speed_name = ui.ask_speed(DEFAULT_SPEED)
    else:
        speed_name = DEFAULT_SPEED

    profile = SPEED_PROFILES[speed_name]
    workers = args.workers if args.workers is not None else profile.workers
    if workers > 4:
        print(
            "Peringatan: >4 worker. Uji 20-30 item tanpa 90309999/penolakan dulu; "
            "jika muncul penolakan, turunkan ke 4."
        )

    session_path = Path(args.session)
    out_dir = Path(args.out_dir)

    ui.welcome(
        version="1.0.0",
        speed=speed_name,
        out_dir=str(out_dir),
        session_path=str(session_path),
    )

    # 1. Get/validate shop link.
    if args.link:
        try:
            slug = parse_store_link(args.link)
        except LinkError as exc:
            ui.error("Gagal. Tautan tidak valid, ikuti panduan!")
            print(f"Detail: {exc}")
            return 1
    else:
        try:
            slug = parse_store_link(ui.ask_link())
        except LinkError as exc:
            ui.error("Gagal. Tautan tidak valid, ikuti panduan!")
            print(f"Detail: {exc}")
            return 1

    print(f"Toko: {slug}")

    # 2. Use an existing session if it is valid for this store; otherwise ask
    # for a new cURL. The check uses the list endpoint used by scraping.
    resolved = resolve_credentials(args, slug, session_path)
    if resolved is None:
        return 1
    creds, data, source = resolved
    if source == "session":
        print("Memakai session.json yang masih valid.")
    elif source == "curl-file":
        print("Session dari file sudah aktif.")
    else:
        print("Session baru sudah aktif.")

    # 3. Scrape.
    ui.session_valid(slug, (data or {}).get("name") or slug, speed_name, str(out_dir))
    print("Memulai scraping...", flush=True)

    with ui.progress() as progress:
        task = progress.add_task("Scraping", total=None)

        def callback(done: int, total: int) -> None:
            progress.update(task, completed=done, total=total)

        try:
            count = scrape_full(
                creds,
                slug,
                out_dir,
                workers,
                refresh=args.refresh,
                max_items=args.max_items,
                page_delay=profile.page_delay,
                item_delay=profile.item_delay,
                progress_callback=callback,
            )
        except SessionExpired:
            remove_session(session_path)
            ui.error("Session tidak valid. session.json dihapus. Mulai ulang program.")
            return 1
        except ScrapeError as exc:
            ui.error("Gagal melakukan scraping, informasi kesalahan (kirim ke developer):")
            print(str(exc))
            return 1

    if args.max_items:
        ui.success(str(out_dir / f"{slug}.test.json"), count)
    else:
        ui.success(str(out_dir / f"{slug}.json"), count)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())