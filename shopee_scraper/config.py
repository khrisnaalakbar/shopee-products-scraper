"""Configuration and speed profiles for the Shopee scraper."""

from __future__ import annotations

from dataclasses import dataclass


BASE = "https://shopee.co.id"
LIST_URL = BASE + "/api/v4/shop/get_products_tab_data_v2"
IMAGE_CDN = "https://down-id.img.susercontent.com/file/{}.webp"

DEFAULT_SESSION = "./session.json"
DEFAULT_PRODUCTS = "./products"
DEFAULT_SPEED = "normal"

SESSION_TIMEOUT = 30
MAX_RETRIES = 3
RETRY_DELAYS = (30, 60, 120)


@dataclass(frozen=True)
class SpeedProfile:
    name: str
    workers: int
    page_delay: tuple[float, float]
    item_delay: tuple[float, float]


SPEED_PROFILES: dict[str, SpeedProfile] = {
    "low": SpeedProfile("low", 2, (3, 5), (2, 3)),
    "normal": SpeedProfile("normal", 4, (2, 3), (1, 2)),
    "fast": SpeedProfile("fast", 6, (1, 2), (0.5, 1)),
    "max": SpeedProfile("max", 8, (0.5, 1), (0.3, 0.8)),
}