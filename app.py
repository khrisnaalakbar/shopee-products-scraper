#!/usr/bin/env python3
"""Compatibility entry point. The implementation lives in shopee_scraper/."""

from shopee_scraper.cli import build_parser, main, resolve_credentials
from shopee_scraper.catalog import collect_items, get_list_page
from shopee_scraper.curl import parse_curl, parse_store_link
from shopee_scraper.errors import (
    CurlError,
    LinkError,
    ScrapeError,
    SessionExpired,
)
from shopee_scraper.products import (
    build_record,
    fetch_product,
    image_urls,
    parse_key,
    validate_records,
)
from shopee_scraper.scraper import fetch_missing, scrape_full
from shopee_scraper.session import (
    check_session,
    load_session,
    make_session,
    remove_session,
    replay_curl,
    save_session,
    validate_curl,
)
from shopee_scraper.storage import (
    append_jsonl,
    fsync_file,
    load_existing,
    load_jsonl_products,
    record_key,
    write_json_atomic,
)

if __name__ == "__main__":
    raise SystemExit(main())