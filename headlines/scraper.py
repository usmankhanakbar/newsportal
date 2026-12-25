"""Collects headlines from the newspapers and keeps them in Django's cache.

The cache is file-based (see CACHES in settings.py), so every Gunicorn worker sees the same headlines. A refresh runs
in the background, guarded by a lock file so only one worker (or the refresh_news command) scrapes at a time.
Visitors never wait for a scrape: pages show what's cached and a refresh starts behind them when it's stale.
"""

from __future__ import annotations

import fcntl
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urljoin, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup
from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)

BASE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/130.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

CACHE_KEY = "newshub:papers:v2"
REFRESH_EVERY = getattr(settings, "NEWS_REFRESH_SECONDS", 600)  # stale after 10 minutes
KEEP_FOR = 60 * 60 * 24  # old headlines are still shown for a day if every refresh fails
ARTICLES_PER_PAPER = 40

# ---------------------------------------------------------------------------------------------------------------------
# Fetching and parsing
# ---------------------------------------------------------------------------------------------------------------------


def fetch_html(url: str, timeout: int = 12) -> str | None:
    try:
        r = requests.get(url, headers=BASE_HEADERS, timeout=timeout)
        r.raise_for_status()
        return r.text
    except requests.RequestException as exc:
        log.warning("fetch failed %s: %s", url, exc)
        return None


def clean_text(text: str, limit: int = 220) -> str:
    if not text:
        return ""
    clean = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
    clean = re.sub(r"\s+", " ", clean)
    return (clean[:limit].rsplit(" ", 1)[0] + "…") if len(clean) > limit else clean


def safe_url(url: str, base: str = "") -> str:
    """An absolute http(s) URL, or "" (no javascript:, data: and the like)."""
    if not url:
        return ""
    url = url.strip()
    if url.startswith("//"):
        url = "https:" + url
    elif base and not url.startswith(("http://", "https://")):
        url = urljoin(base, url)
    return url if urlparse(url).scheme in ("http", "https") else ""


def fetch_og_tags(url: str) -> tuple[str, str]:
    html = fetch_html(url, timeout=10)
    if not html:
        return "", ""
    soup = BeautifulSoup(html, "html.parser")

    def meta(prop):
        tag = soup.find("meta", property=prop) or soup.find("meta", attrs={"name": prop})
        return tag.get("content", "").strip() if tag else ""

    image = safe_url(meta("og:image") or meta("twitter:image"), url)
    desc = meta("og:description") or meta("description") or meta("twitter:description")
    return image, clean_text(desc)


def _enrich_one(art: dict) -> dict:
    if art["image"] and art["summary"]:
        return art
    try:
        img, desc = fetch_og_tags(art["link"])
        art["image"] = art["image"] or img
        art["summary"] = art["summary"] or desc
    except Exception as exc:  # one bad page shouldn't stop the rest
        log.warning("enrich failed %s: %s", art["link"], exc)
    return art


def enrich_articles(articles: list[dict], max_workers: int = 8) -> list[dict]:
    todo = [a for a in articles if not (a["image"] and a["summary"])]
    if todo:
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            for _ in as_completed([ex.submit(_enrich_one, a) for a in todo]):
                pass
    return articles


IMG_ATTRS = ["src", "data-src", "data-lazy-src", "data-original", "data-srcset", "srcset"]


def _pick_image(node, base_url: str) -> str:
    if node is None:
        return ""
    for img in node.find_all("img"):
        for attr in IMG_ATTRS:
            val = img.get(attr)
            if not val or val.startswith("data:"):
                continue
            if attr in ("srcset", "data-srcset"):
                val = val.split(",")[0].strip().split(" ")[0]
            val = safe_url(val, base_url)
            if val:
                return val
    for el in node.find_all(style=True):
        m = re.search(r'url\(["\']?(.*?)["\']?\)', el["style"])
        if m and safe_url(m.group(1), base_url):
            return safe_url(m.group(1), base_url)
    return ""


SUMMARY_SELECTORS = [
    "p.summary", "p.excerpt", "p.description", "p.entry-summary", "div.summary", "div.excerpt",
    "div.description", ".story__excerpt", ".story__summary", ".fc-item__standfirst", ".fc-item__summary",
    ".media-body p", ".media-body", "p",
]


def _pick_summary(node) -> str:
    if node is None:
        return ""
    for sel in SUMMARY_SELECTORS:
        el = node.select_one(sel)
        if el:
            text = clean_text(el.get_text(" ", strip=True))
            if len(text) > 20:
                return text
    return ""


def parse_article_links(html: str | None, selectors: list[str], base_url: str, limit: int = ARTICLES_PER_PAPER):
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    articles, seen = [], set()
    for selector in selectors:
        for element in soup.select(selector):
            anchor = element if element.name == "a" else element.find("a")
            if not anchor:
                continue
            title = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))
            link = safe_url(anchor.get("href", ""), base_url)
            if len(title) < 10 or not link or link in seen:
                continue
            seen.add(link)
            container = anchor
            for _ in range(5):
                if container.parent is None:
                    break
                container = container.parent
                if container.find("img") and container.find("p"):
                    break
            articles.append({"title": title, "link": link, "image": _pick_image(container, base_url),
                             "summary": _pick_summary(container)})
            if len(articles) >= limit:
                return articles
    return articles


def _image_from_entry(entry) -> str:
    for media in (entry.get("media_content") or []), (entry.get("media_thumbnail") or []):
        if media and isinstance(media, list) and media[0].get("url"):
            return safe_url(media[0]["url"])
    for enc in entry.get("enclosures") or []:
        if enc.get("type", "").startswith("image"):
            return safe_url(enc.get("href") or enc.get("url") or "")
    body = entry.get("summary", "") or entry.get("description", "")
    if body:
        img = BeautifulSoup(body, "html.parser").find("img")
        if img and img.get("src"):
            return safe_url(img["src"])
    return ""


def _iso_utc(struct):
    from .archive import iso_utc  # imported late: archive needs Django's apps to be ready
    return iso_utc(struct)


def fetch_rss(feed_urls: list[str], limit: int = ARTICLES_PER_PAPER) -> list[dict]:
    for feed_url in feed_urls:
        try:
            r = requests.get(feed_url, headers=BASE_HEADERS, timeout=12)
            r.raise_for_status()
            feed = feedparser.parse(r.content)
            articles, seen = [], set()
            for entry in feed.entries:
                title = re.sub(r"\s+", " ", entry.get("title", "")).strip()
                link = safe_url(entry.get("link", ""))
                if not title or not link or link in seen:
                    continue
                seen.add(link)
                articles.append({
                    "title": title,
                    "link": link,
                    "image": _image_from_entry(entry),
                    "summary": clean_text(entry.get("summary", "") or entry.get("description", "")),
                    "published": _iso_utc(entry.get("published_parsed") or entry.get("updated_parsed")),
                })
                if len(articles) >= limit:
                    break
            if articles:
                return articles
        except Exception as exc:
            log.warning("rss failed %s: %s", feed_url, exc)
    return []


# ---------------------------------------------------------------------------------------------------------------------
# The papers
# ---------------------------------------------------------------------------------------------------------------------


def get_dawn():
    articles = fetch_rss(["https://www.dawn.com/feeds/home"])
    if not articles:
        articles = parse_article_links(fetch_html("https://www.dawn.com/"),
                                       ["h2.story__title a", "h2 a[href]", "h3 a[href]"], "https://www.dawn.com/")
    return enrich_articles(articles)


def get_the_news():
    articles = parse_article_links(
        fetch_html("https://www.thenews.com.pk/today"),
        ["li.print-list__item h2 a", "h2.fc-item__title a", "h2 a[href]", "h3 a[href]"],
        "https://www.thenews.com.pk/")
    return enrich_articles(articles)


def get_business_recorder():
    articles = fetch_rss(["https://www.brecorder.com/feeds/latest-news", "https://www.brecorder.com/feeds/pakistan"])
    if not articles:
        articles = parse_article_links(fetch_html("https://www.brecorder.com/"),
                                       ["h2.story__title a", "h2 a[href*='/news/']", "h3 a[href*='/news/']"],
                                       "https://www.brecorder.com/")
    return enrich_articles(articles)


PT_STORY = re.compile(r"^https://(www\.)?pakistantoday\.com\.pk/20\d\d/\d\d/\d\d/[^/?#]+")


def get_pakistan_today():
    # The redesigned site has no RSS feed; its stories live at /YYYY/MM/DD/slug and are headed h2-h4 on the front page.
    found = parse_article_links(fetch_html("https://www.pakistantoday.com.pk/"),
                                ["h2 a[href]", "h3 a[href]", "h4 a[href]", "a[href*='pakistantoday.com.pk/20']",
                                 "a[href^='/20']"],
                                "https://www.pakistantoday.com.pk/", limit=ARTICLES_PER_PAPER * 3)
    articles = [a for a in found if PT_STORY.match(a["link"])][:ARTICLES_PER_PAPER]
    return enrich_articles(articles)


def get_tribune():
    articles = fetch_rss(["https://tribune.com.pk/feed/home", "https://tribune.com.pk/pakistan/feed/",
                          "https://tribune.com.pk/feed/pakistan"])
    if not articles:
        articles = parse_article_links(
            fetch_html("https://tribune.com.pk/"),
            ["a[href*='/story/']", "h2 a[href]", "h3 a[href]", "article a[href]"], "https://tribune.com.pk/")
    return enrich_articles(articles)


def get_daily_times():
    articles = fetch_rss(["https://dailytimes.com.pk/feed/"])
    if not articles:
        articles = parse_article_links(
            fetch_html("https://dailytimes.com.pk/"),
            ["h1.entry-title a", "h2.entry-title a", "h3.entry-title a", "h4.entry-title a", "article a[href]",
             ".jeg_post_title a", ".entry-title a"], "https://dailytimes.com.pk/")
    return enrich_articles(articles)


def get_nation():
    articles = parse_article_links(
        fetch_html("https://www.nation.com.pk/Todays-Paper"),
        ["article.jeg_post h3.jeg_post_title a", "h3.jeg_post_title a", "article h2 a[href]", "article h3 a[href]"],
        "https://www.nation.com.pk/")
    return enrich_articles(articles)


# key -> display name, page URL name, fetcher, the domains its articles live on (for summaries)
PAPERS = {
    "brecorder": {"name": "Business Recorder", "url_name": "brecorder", "fetcher": get_business_recorder,
                  "domains": ["brecorder.com"]},
    "pakistan_today": {"name": "Pakistan Today", "url_name": "pakistantoday", "fetcher": get_pakistan_today,
                       "domains": ["pakistantoday.com.pk"]},
    "tribune": {"name": "Express Tribune", "url_name": "tribune", "fetcher": get_tribune,
                "domains": ["tribune.com.pk"]},
    "daily_times": {"name": "Daily Times", "url_name": "dailytimes", "fetcher": get_daily_times,
                    "domains": ["dailytimes.com.pk"]},
    "nation": {"name": "The Nation", "url_name": "thenation", "fetcher": get_nation, "domains": ["nation.com.pk"]},
    # Off by default (NEWSHUB_SKIP_PAPERS): their Cloudflare protection refuses requests from data-centre servers.
    "dawn": {"name": "Dawn", "url_name": "dawn", "fetcher": get_dawn, "domains": ["dawn.com"]},
    "the_news": {"name": "The News", "url_name": "thenews", "fetcher": get_the_news, "domains": ["thenews.com.pk"]},
}

def active_papers() -> dict:
    """PAPERS minus the ones settings.NEWSHUB_SKIP_PAPERS turns off."""
    skip = set(getattr(settings, "NEWSHUB_SKIP_PAPERS", []) or [])
    return {k: m for k, m in PAPERS.items() if k not in skip}


ALLOWED_DOMAINS = sorted({d for p in PAPERS.values() for d in p["domains"]})


def is_paper_url(url: str) -> bool:
    """True for http(s) links on one of the papers' own sites (summaries only ever fetch these)."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme in ("http", "https") and any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS)


# ---------------------------------------------------------------------------------------------------------------------
# Cache and refresh
# ---------------------------------------------------------------------------------------------------------------------


def get_snapshot() -> dict:
    """{"papers": {key: {"name", "articles"}}, "updated": unix time} or {} when nothing has been fetched yet."""
    return cache.get(CACHE_KEY) or {}


def is_stale(snapshot: dict) -> bool:
    return not snapshot or time.time() - snapshot.get("updated", 0) > REFRESH_EVERY


def _lock_path() -> Path:
    path = Path(getattr(settings, "NEWS_LOCK_FILE", Path(settings.BASE_DIR) / ".newscache" / "refresh.lock"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def refresh_all(only_if_stale: bool = False) -> bool:
    """Scrapes every paper and stores the result. Returns False if another process is already refreshing."""
    with open(_lock_path(), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        if only_if_stale and not is_stale(get_snapshot()):
            return True
        previous = get_snapshot().get("papers", {})

        def one(key, meta):
            try:
                return key, meta["fetcher"]()
            except Exception as exc:
                log.exception("scrape %s failed: %s", key, exc)
                return key, []

        papers = {}
        active = active_papers()
        if not active:
            return True
        with ThreadPoolExecutor(max_workers=len(active)) as ex:
            for fut in as_completed([ex.submit(one, k, m) for k, m in active.items()]):
                key, articles = fut.result()
                if not articles and previous.get(key, {}).get("articles"):
                    articles = previous[key]["articles"]  # keep yesterday's list rather than an empty one
                papers[key] = {"name": PAPERS[key]["name"], "articles": articles[:ARTICLES_PER_PAPER]}
        cache.set(CACHE_KEY, {"papers": papers, "updated": time.time()}, KEEP_FOR)
        log.info("headlines refreshed: %s", {k: len(v["articles"]) for k, v in papers.items()})
        try:  # the archive is a bonus: a database problem must not stop the front page from updating
            from .archive import save_articles
            new, _ = save_articles(papers)
            log.info("archive: %d new stories", new)
        except Exception as exc:
            log.exception("saving to the archive failed: %s", exc)
        return True


_thread_lock = threading.Lock()
_thread: threading.Thread | None = None


def refresh_in_background() -> None:
    """Starts one background refresh in this process if the cache is stale (other processes are kept out by the lock)."""
    global _thread
    if os.environ.get("NEWSHUB_NO_BACKGROUND_REFRESH") == "1":
        return
    if not is_stale(get_snapshot()):
        return
    with _thread_lock:
        if _thread and _thread.is_alive():
            return
        _thread = threading.Thread(target=refresh_all, kwargs={"only_if_stale": True}, daemon=True)
        _thread.start()


def papers_for_display() -> tuple[dict, float | None]:
    """The papers to show, in display order, and when they were fetched.

    Before the first refresh every active paper is listed (with empty lists). After it, a paper with no headlines
    (its site blocked or failed) is left out of the nav, the front page and the Daily News tabs."""
    snapshot = get_snapshot()
    refresh_in_background()
    stored = snapshot.get("papers", {})
    updated = snapshot.get("updated")
    papers = {key: paper_entry(key, stored.get(key, {}).get("articles", [])) for key in active_papers()}
    if updated:
        papers = {k: p for k, p in papers.items() if p["articles"]}
    return papers, updated


def paper_entry(key: str, articles=None) -> dict:
    meta = PAPERS[key]
    return {"key": key, "name": meta["name"], "url_name": meta["url_name"], "articles": articles or []}
