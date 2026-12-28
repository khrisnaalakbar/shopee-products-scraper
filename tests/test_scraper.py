import argparse
import builtins
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from shopee_scraper import catalog, cli, config, curl, errors, products, scraper, session, ui


class ScraperTests(unittest.TestCase):
    def test_parse_curl_post_body_and_cookie(self):
        curl_text = (
            "curl 'https://shopee.co.id/api/v4/shop/get_shop_base_v2' "
            "-H 'accept: application/json' "
            "-b 'SPC_U=123' "
            "--data-raw '{\"username\":\"cncstore_bandung\"}'"
        )
        creds = curl.parse_curl(curl_text)
        self.assertEqual(creds["method"], "POST")
        self.assertEqual(creds["headers"]["Cookie"], "SPC_U=123")
        self.assertEqual(json.loads(creds["body"])["username"], "cncstore_bandung")

    def test_parse_store_link(self):
        self.assertEqual(
            curl.parse_store_link("https://shopee.co.id/cncstore_bandung?tab=produk"),
            "cncstore_bandung",
        )
        with self.assertRaises(curl.LinkError):
            curl.parse_store_link("https://shopee.co.id/product/62956347/43800029119")

    def test_validate_records_rejects_incomplete_data(self):
        valid = {
            "shopid": 1,
            "itemid": 10,
            "nama": "Product",
            "harga": 100000,
            "deskripsi": "Description",
            "gambar": ["https://example.com/a.webp"],
            "stok": 3,
            "varian": [
                {
                    "nama": "A",
                    "model_id": None,
                    "stok": 1,
                    "gambar": ["https://example.com/a.webp"],
                    "tier": "Standard",
                },
                {
                    "nama": "B",
                    "model_id": None,
                    "stok": 2,
                    "gambar": ["https://example.com/a.webp"],
                    "tier": "Standard",
                },
            ],
            "link": "https://shopee.co.id/product/1/10",
            "fetched_at": "2026-01-01T00:00:00+0700",
        }
        products.validate_records([valid])

        empty_desc = {**valid, "deskripsi": "   "}
        with self.assertRaises(errors.ScrapeError):
            products.validate_records([empty_desc])

        stock_mismatch = {**valid, "stok": 4}
        with self.assertRaises(errors.ScrapeError):
            products.validate_records([stock_mismatch])

    def test_collect_items_max_truncates_first_page(self):
        pages = [
            {
                "total": 120,
                "item_cards": [
                    {"item_card_data": {"item": {"shopid": 1, "itemid": i, "name": f"P{i}"}}}
                    for i in range(1, 51)
                ],
                "no_more": False,
            }
        ]
        calls = {"n": 0}

        def fake_list(session, username, offset, limit=50):
            calls["n"] += 1
            return pages[0]

        with mock.patch.object(catalog, "get_list_page", side_effect=fake_list):
            with mock.patch.object(catalog.time, "sleep", return_value=None):
                items, total = catalog.collect_items(object(), "tokobandung", max_items=5)

        self.assertEqual(len(items), 5)
        self.assertEqual(total, 120)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(items[-1]["itemid"], 5)

    def test_check_session_uses_list_endpoint(self):
        class Response:
            def __init__(self, payload):
                self.status_code = 200
                self.text = json.dumps(payload)

            def json(self):
                return json.loads(self.text)

        class Session:
            def __init__(self, payload):
                self.payload = payload

            def post(self, *args, **kwargs):
                return Response(self.payload)

        with mock.patch.object(session, "make_session", return_value=Session({"error": 0, "data": {"total": 3}})):
            ok, reason, data = session.check_session({}, "tokobandung")
            self.assertTrue(ok)
            self.assertEqual(reason, "ok")
            self.assertEqual(data["total"], 3)

        with mock.patch.object(session, "make_session", return_value=Session({"error": 90309999, "is_login": True})):
            ok, reason, _ = session.check_session({}, "tokobandung")
            self.assertFalse(ok)
            self.assertEqual(reason, "cookie")

        with mock.patch.object(session, "make_session", return_value=Session({"error": 36801302})):
            ok, reason, _ = session.check_session({}, "tokobandung")
            self.assertFalse(ok)
            self.assertEqual(reason, "link")

    def test_scrape_failure_then_resume(self):
        items = [
            {"shopid": 1, "itemid": 10, "name": "A"},
            {"shopid": 1, "itemid": 11, "name": "B"},
            {"shopid": 1, "itemid": 12, "name": "C"},
        ]

        def record(item):
            return {
                "shopid": 1,
                "itemid": item["itemid"],
                "nama": item["name"],
                "harga": 100000,
                "deskripsi": "Description",
                "gambar": ["https://example.com/a.webp"],
                "stok": 1,
                "varian": [
                    {
                        "nama": "Standard",
                        "model_id": None,
                        "stok": 1,
                        "gambar": ["https://example.com/a.webp"],
                        "tier": "Standard",
                    }
                ],
                "link": "https://shopee.co.id/product/1/10",
                "fetched_at": "2026-01-01T00:00:00+0700",
            }

        state = {"fail_twelve": True}
        fetched = []

        def fake_fetch(creds, item):
            fetched.append(item["itemid"])
            if state["fail_twelve"] and item["itemid"] == 12:
                raise RuntimeError("temporary failure")
            return record(item)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            with mock.patch.object(scraper, "collect_items", return_value=(items, 3)):
                with mock.patch.object(scraper, "fetch_product", side_effect=fake_fetch):
                    with contextlib.redirect_stdout(io.StringIO()):
                        with self.assertRaises(errors.ScrapeError):
                            scraper.scrape_full(
                                {"headers": {}, "cookie": ""},
                                "tokobandung",
                                out,
                                workers=2,
                                refresh=False,
                                max_items=0,
                            )

                    self.assertFalse((out / "tokobandung.json").exists())
                    self.assertEqual(len((out / "tokobandung.progress.jsonl").read_text().splitlines()), 2)
                    self.assertEqual(len((out / "tokobandung.failed.jsonl").read_text().splitlines()), 1)

                    state["fail_twelve"] = False
                    fetched.clear()
                    with contextlib.redirect_stdout(io.StringIO()):
                        scraper.scrape_full(
                            {"headers": {}, "cookie": ""},
                            "tokobandung",
                            out,
                            workers=2,
                            refresh=False,
                            max_items=0,
                        )

                    final = json.loads((out / "tokobandung.json").read_text())
                    self.assertEqual(len(final), 3)
                    self.assertEqual(fetched, [12])
                    self.assertEqual(len((out / "tokobandung.progress.jsonl").read_text().splitlines()), 3)

    def test_test_mode_does_not_touch_final_or_progress(self):
        items = [{"shopid": 1, "itemid": i, "name": f"P{i}"} for i in range(1, 11)]

        def record(item):
            return {
                "shopid": 1,
                "itemid": item["itemid"],
                "nama": item["name"],
                "harga": 100000,
                "deskripsi": "Description",
                "gambar": ["https://example.com/a.webp"],
                "stok": 1,
                "varian": [
                    {
                        "nama": "Standard",
                        "model_id": None,
                        "stok": 1,
                        "gambar": ["https://example.com/a.webp"],
                        "tier": "Standard",
                    }
                ],
                "link": "https://shopee.co.id/product/1/1",
                "fetched_at": "2026-01-01T00:00:00+0700",
            }

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            final = out / "tokobandung.json"
            progress = out / "tokobandung.progress.jsonl"
            final.write_text(json.dumps([record(items[0])]), encoding="utf-8")
            progress.write_text("", encoding="utf-8")

            with mock.patch.object(
                scraper,
                "collect_items",
                side_effect=lambda session, username, max_items=0, page_delay=(2, 3): (items[:max_items], 10),
            ):
                with mock.patch.object(scraper, "fetch_product", side_effect=lambda creds, item: record(item)):
                    with contextlib.redirect_stdout(io.StringIO()):
                        scraper.scrape_full(
                            {"headers": {}, "cookie": ""},
                            "tokobandung",
                            out,
                            workers=2,
                            refresh=False,
                            max_items=5,
                        )

            self.assertEqual(len(json.loads(final.read_text())), 1)
            self.assertEqual(progress.read_text(encoding="utf-8"), "")
            self.assertEqual(len(json.loads((out / "tokobandung.test.json").read_text())), 5)

    def test_resolve_uses_valid_session_without_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            session_path = Path(tmp) / "session.json"
            old = {"url": "https://old", "headers": {"Cookie": "x"}, "body": "", "method": "GET"}
            session_path.write_text(json.dumps(old), encoding="utf-8")
            args = argparse.Namespace(curl_file=None, no_session=False)
            with mock.patch.object(
                cli, "check_session", return_value=(True, "ok", {"name": "Toko"})
            ) as check:
                with mock.patch.object(
                    ui, "prompt_curl", side_effect=AssertionError("tidak boleh meminta cURL")
                ):
                    result = cli.resolve_credentials(args, "tokobandung", session_path)

            self.assertIsNotNone(result)
            creds, data, source = result
            self.assertEqual(source, "session")
            self.assertEqual(creds, old)
            self.assertEqual(data["name"], "Toko")
            check.assert_called_once()

    def test_resolve_prompts_after_invalid_session(self):
        curl = (
            "curl 'https://shopee.co.id/api/v4/shop/get_products_tab_data_v2' "
            "-H 'accept: application/json' -b 'SPC_U=new' "
            "--data-raw '{\"username\":\"tokobandung\"}'"
        )
        with tempfile.TemporaryDirectory() as tmp:
            session_path = Path(tmp) / "session.json"
            old = {"url": "https://old", "headers": {"Cookie": "old"}, "body": "", "method": "GET"}
            session_path.write_text(json.dumps(old), encoding="utf-8")
            args = argparse.Namespace(curl_file=None, no_session=False)
            with mock.patch.object(
                cli,
                "check_session",
                side_effect=[
                    (False, "cookie", None),
                    (True, "ok", {"name": "Toko Baru"}),
                ],
            ):
                with mock.patch.object(ui, "prompt_curl", return_value=curl):
                    with mock.patch.object(cli, "validate_curl", return_value=None):
                        result = cli.resolve_credentials(args, "tokobandung", session_path)

            self.assertIsNotNone(result)
            creds, data, source = result
            self.assertEqual(source, "curl")
            self.assertEqual(data["name"], "Toko Baru")
            self.assertEqual(session.load_session(session_path)["url"], "https://shopee.co.id/api/v4/shop/get_products_tab_data_v2")
            self.assertNotEqual(session.load_session(session_path), old)

    def test_resolve_no_session_ignores_existing_file(self):
        curl = (
            "curl 'https://shopee.co.id/api/v4/shop/get_products_tab_data_v2' "
            "-H 'accept: application/json' -b 'SPC_U=new' "
            "--data-raw '{\"username\":\"tokobandung\"}'"
        )
        with tempfile.TemporaryDirectory() as tmp:
            session_path = Path(tmp) / "session.json"
            old = {"url": "https://old", "headers": {"Cookie": "old"}, "body": "", "method": "GET"}
            session_path.write_text(json.dumps(old), encoding="utf-8")
            args = argparse.Namespace(curl_file=None, no_session=True)
            with mock.patch.object(
                cli, "check_session", return_value=(True, "ok", {"name": "Toko"})
            ) as check:
                with mock.patch.object(ui, "prompt_curl", return_value=curl):
                    with mock.patch.object(cli, "validate_curl", return_value=None):
                        result = cli.resolve_credentials(args, "tokobandung", session_path)

            self.assertIsNotNone(result)
            self.assertEqual(result[2], "curl")
            self.assertEqual(check.call_count, 1)
            self.assertNotEqual(session.load_session(session_path), old)

    def test_resolve_curl_file_uses_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            curl_file = Path(tmp) / "curl.txt"
            curl_file.write_text(
                "curl 'https://shopee.co.id/api/v4/shop/get_products_tab_data_v2' "
                "-H 'accept: application/json' -b 'SPC_U=file' "
                "--data-raw '{\"username\":\"tokobandung\"}'",
                encoding="utf-8",
            )
            session_path = Path(tmp) / "session.json"
            args = argparse.Namespace(curl_file=str(curl_file), no_session=False)
            with mock.patch.object(
                cli, "check_session", return_value=(True, "ok", {"name": "Toko"})
            ) as check:
                with mock.patch.object(ui, "prompt_curl", side_effect=AssertionError("tidak boleh")):
                    with mock.patch.object(cli, "validate_curl", return_value=None):
                        result = cli.resolve_credentials(args, "tokobandung", session_path)

            self.assertIsNotNone(result)
            self.assertEqual(result[2], "curl-file")
            check.assert_called_once()
            self.assertTrue(session_path.exists())

    def test_prompt_curl_requires_double_enter(self):
        with mock.patch.object(
            builtins,
            "input",
            side_effect=["curl 'https://shopee.co.id/x'", "", ""],
        ):
            result = ui.prompt_curl()
        self.assertEqual(result, "curl 'https://shopee.co.id/x'")

    def test_prompt_curl_keeps_multiline_until_submit(self):
        lines = [
            "curl 'https://shopee.co.id/api/v4/shop/get_products_tab_data_v2' -H 'accept: application/json'",
            "  --data-raw '{\"username\":\"tokobandung\"}'",
            "",
            "",
        ]
        with mock.patch.object(builtins, "input", side_effect=lines):
            result = ui.prompt_curl()
        self.assertEqual(
            result,
            "curl 'https://shopee.co.id/api/v4/shop/get_products_tab_data_v2' -H 'accept: application/json'\n"
            "  --data-raw '{\"username\":\"tokobandung\"}'",
        )
        creds = curl.parse_curl(result)
        self.assertEqual(creds["method"], "POST")
        self.assertEqual(json.loads(creds["body"])["username"], "tokobandung")

    def test_speed_profiles(self):
        self.assertEqual(config.SPEED_PROFILES["low"].workers, 2)
        self.assertEqual(config.SPEED_PROFILES["normal"].workers, 4)
        self.assertEqual(config.SPEED_PROFILES["fast"].workers, 6)
        self.assertEqual(config.SPEED_PROFILES["max"].workers, 8)

    def test_fetch_missing_progress_callback(self):
        item = {"shopid": 1, "itemid": 10}
        record = {
            "shopid": 1,
            "itemid": 10,
            "nama": "A",
            "harga": 100000,
            "deskripsi": "Description",
            "gambar": ["https://example.com/a.webp"],
            "stok": 1,
            "varian": [
                {
                    "nama": "Standard",
                    "model_id": None,
                    "stok": 1,
                    "gambar": ["https://example.com/a.webp"],
                    "tier": "Standard",
                }
            ],
            "link": "https://shopee.co.id/product/1/10",
            "fetched_at": "2026-01-01T00:00:00+0700",
        }
        calls = []
        with mock.patch.object(scraper, "fetch_product", return_value=record):
            records = scraper.fetch_missing(
                {},
                [item],
                workers=1,
                item_delay=(0, 0),
                progress_callback=lambda done, total: calls.append((done, total)),
            )
        self.assertEqual(len(records), 1)
        self.assertEqual(calls, [(1, 1)])

    def test_cli_main_test_mode_writes_only_test_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            session = out / "session.json"
            args = [
                "app.py",
                "--link",
                "https://shopee.co.id/tokobandung",
                "--session",
                str(session),
                "--out-dir",
                str(out),
                "--max-items",
                "2",
                "--speed",
                "normal",
            ]
            creds = {"url": "https://example", "headers": {}, "body": None, "method": "GET"}

            def fake_scrape(*args, **kwargs):
                (out / "tokobandung.test.json").write_text(
                    json.dumps([{"shopid": 1, "itemid": 1}, {"shopid": 1, "itemid": 2}]),
                    encoding="utf-8",
                )
                return 2

            with mock.patch.object(sys, "argv", args), mock.patch.object(
                cli, "resolve_credentials", return_value=(creds, {"name": "Toko"}, "session")
            ), mock.patch.object(cli, "scrape_full", side_effect=fake_scrape):
                self.assertEqual(cli.main(), 0)

            self.assertEqual(len(json.loads((out / "tokobandung.test.json").read_text())), 2)
            self.assertFalse((out / "tokobandung.json").exists())

    def test_default_paths_use_session_and_products(self):
        self.assertEqual(config.DEFAULT_SESSION, "./session.json")
        self.assertEqual(config.DEFAULT_PRODUCTS, "./products")


if __name__ == "__main__":
    unittest.main()