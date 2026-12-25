"""Scrape sale deals from Daraz, PriceOye and other Pakistani stores."""

from __future__ import annotations

import logging
import re
import time
from datetime import timedelta

import requests
from bs4 import BeautifulSoup
from django.conf import settings
from django.utils import timezone

from .models import Deal, Store

log = logging.getLogger(__name__)

DARAZ_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}

# Search keywords for Daraz. Each keyword is scraped separately, then deduplicated.
DARAZ_KEYWORDS = getattr(settings, "SALES_DARAZ_KEYWORDS", [
    "laptop", "mobile", "earbuds", "smart watch", "home appliance",
])

# PriceOye category URLs to scrape (requires Selenium)
PRICEOYE_URLS = getattr(settings, "SALES_PRICEOYE_URLS", [
    "https://priceoye.pk/mobiles",
    "https://priceoye.pk/earbuds",
])


def _get_or_create_store(name: str, slug: str, kind: str, website: str) -> Store:
    store, _ = Store.objects.get_or_create(
        slug=slug,
        defaults={"name": name, "kind": kind, "website": website, "is_active": True},
    )
    return store


# ---------------------------------------------------------------------------
# Daraz: JSON endpoint (no browser needed)
# ---------------------------------------------------------------------------

def fetch_daraz_deals(keyword: str, max_items: int = 20) -> list[dict]:
    """Scrape Daraz search results via the ajax JSON endpoint."""
    url = "https://www.daraz.pk/catalog/"
    params = {"ajax": "true", "q": keyword, "page": 1}
    try:
        r = requests.get(url, params=params, headers=DARAZ_HEADERS, timeout=15)
        r.raise_for_status()
        data = r.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("Daraz scrape failed for %r: %s", keyword, exc)
        return []

    items = (data.get("mods") or {}).get("listItems") or []
    deals = []
    for item in items[:max_items]:
        name = (item.get("name") or "").strip()
        price = item.get("price")
        original = item.get("originalPrice")
        if not name or not price:
            continue
        # Skip sponsored items (they usually lack a real discount)
        if item.get("isSponsored"):
            continue
        deals.append({
            "title": name[:200],
            "price": int(price),
            "original_price": int(original) if original and int(original) > int(price) else None,
            "url": item.get("itemUrl") or item.get("productUrl") or "",
            "image_url": item.get("image") or "",
            "store_slug": "daraz",
            "category": _guess_category(name),
            "note": f"Scraped from Daraz search: {keyword}",
        })
    return deals


def _guess_category(title: str) -> str:
    """Rough category from the product title."""
    t = title.lower()
    if any(w in t for w in ("laptop", "notebook", "macbook")):
        return "laptops"
    if any(w in t for w in ("mobile", "phone", "iphone", "samsung", "pixel")):
        return "mobiles"
    if any(w in t for w in ("earbud", "headphone", "speaker", "airpod")):
        return "audio"
    if any(w in t for w in ("watch", "smartwatch")):
        return "wearables"
    if any(w in t for w in ("fridge", "washing", "ac ", "air conditioner", "tv ", "television")):
        return "appliances"
    return "other"


# ---------------------------------------------------------------------------
# PriceOye: headless browser (Selenium)
# ---------------------------------------------------------------------------

def fetch_priceoye_deals(url: str, max_items: int = 20) -> list[dict]:
    """Scrape PriceOye category page with Selenium (infinite scroll)."""
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
    except ImportError:
        log.warning("Selenium not installed; skipping PriceOye")
        return []

    options = Options()
    options.add_argument("--headless")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("user-agent=" + DARAZ_HEADERS["User-Agent"])

    driver = None
    try:
        driver = webdriver.Chrome(options=options)
        driver.get(url)
        # Wait for product cards to render
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".product-card, .pkc, [class*='product']"))
        )
        # Scroll to trigger lazy loading
        for _ in range(3):
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(1.5)

        soup = BeautifulSoup(driver.page_source, "html.parser")
        deals = []
        # PriceOye product cards typically have a title, price, and old price
        for card in soup.select(".product-card, .pkc, [class*='product-card']")[:max_items]:
            title_el = card.select_one("h3, h2, .title, [class*='title']")
            price_el = card.select_one(".price, [class*='price']")
            old_el = card.select_one(".old-price, .price-old, [class*='old']")
            img_el = card.select_one("img")
            link_el = card.select_one("a[href]")
            if not title_el or not price_el:
                continue

            title = title_el.get_text(strip=True)
            price_text = re.sub(r"[^\d]", "", price_el.get_text())
            if not price_text:
                continue
            price = int(price_text)
            original = None
            if old_el:
                old_text = re.sub(r"[^\d]", "", old_el.get_text())
                if old_text and int(old_text) > price:
                    original = int(old_text)

            deals.append({
                "title": title[:200],
                "price": price,
                "original_price": original,
                "url": link_el["href"] if link_el else "",
                "image_url": img_el["src"] if img_el and img_el.get("src") else "",
                "store_slug": "priceoye",
                "category": _guess_category(title),
                "note": f"Scraped from PriceOye: {url}",
            })
        return deals
    except Exception as exc:
        log.warning("PriceOye scrape failed for %s: %s", url, exc)
        return []
    finally:
        if driver:
            driver.quit()


# ---------------------------------------------------------------------------
# Save to database
# ---------------------------------------------------------------------------

def save_deals(deals: list[dict], source: str) -> int:
    """Upsert scraped deals into the Deal model. Returns count of new/updated."""
    stores = {
        "daraz": _get_or_create_store("Daraz", "daraz", "marketplace", "https://www.daraz.pk"),
        "priceoye": _get_or_create_store("PriceOye", "priceoye", "price_comparison", "https://priceoye.pk"),
    }
    now = timezone.now()
    saved = 0
    for d in deals:
        store = stores.get(d["store_slug"])
        if not store:
            continue
        # Use URL as the natural key; if missing, skip
        url = (d.get("url") or "").strip()
        if not url:
            continue
        Deal.objects.update_or_create(
            url=url,
            defaults={
                "store": store,
                "title": d["title"],
                "price": d["price"],
                "original_price": d.get("original_price"),
                "image_url": d.get("image_url", ""),
                "category": d.get("category", "other"),
                "note": d.get("note", ""),
                "is_active": True,
                "featured": False,
                "is_affiliate": False,
                "starts_at": now,
                "ends_at": now + timedelta(days=7),  # scraped deals expire after 7 days by default
            },
        )
        saved += 1
    return saved


def scrape_all() -> dict:
    """Run all scrapers and return a summary."""
    results = {"daraz": 0, "priceoye": 0}

    # Daraz: iterate keywords
    for kw in DARAZ_KEYWORDS:
        deals = fetch_daraz_deals(kw)
        results["daraz"] += save_deals(deals, f"daraz:{kw}")
        time.sleep(1)  # be polite

    # PriceOye: iterate category URLs
    for url in PRICEOYE_URLS:
        deals = fetch_priceoye_deals(url)
        results["priceoye"] += save_deals(deals, f"priceoye:{url}")
        time.sleep(2)

    log.info("Sales scrape complete: %s", results)
    return results