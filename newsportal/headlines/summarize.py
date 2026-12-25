"""Short summaries for the hover cards.

For an article on one of the papers' sites, fetch the page, collect the story's paragraphs and pick its two or three
most informative sentences (word-frequency scoring, kept in their original order). Results are cached for a day, so
each article is fetched at most once. Nothing but the five newspapers' domains is ever fetched.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter

from bs4 import BeautifulSoup
from django.core.cache import cache

from .scraper import clean_text, fetch_html, is_paper_url

SUMMARY_CACHE_SECONDS = 60 * 60 * 24
MAX_SENTENCES = 3
MAX_WORDS = 75

# Where each site keeps the story text, most specific first; "article p" and "p" are the fallbacks.
BODY_SELECTORS = [
    ".story__content p", ".story-content p", ".story-text p", ".detail-desc p", ".detail-content p",
    ".entry-content p", ".jeg_post_content p", ".content-area p", "[itemprop='articleBody'] p",
    "article p", "main p", "p",
]

STOPWORDS = set("""
a about above after again against all also am an and any are as at be because been before being below between both but
by can could did do does doing down during each few for from further had has have having he her here hers herself him
himself his how i if in into is it its itself just me more most my myself no nor not now of off on once only or other
our ours ourselves out over own said same say says she should so some such than that the their theirs them themselves
then there these they this those through to too under until up very was we were what when where which while who whom
why will with would you your yours yourself yourselves mr ms one two new year years told per cent percent
""".split())

JUNK = re.compile(r"(subscribe|newsletter|follow us|click here|read more|copyright|all rights reserved|whatsapp|"
                  r"facebook|twitter|instagram|download the app|advertisement|cookie)", re.I)


def _paragraphs(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "aside", "nav", "footer", "header", "form", "figure"]):
        tag.decompose()
    for selector in BODY_SELECTORS:
        paras = [re.sub(r"\s+", " ", p.get_text(" ", strip=True)) for p in soup.select(selector)]
        paras = [p for p in paras if len(p.split()) >= 8 and not JUNK.search(p)]
        if sum(len(p.split()) for p in paras) >= 60:
            return paras
    return []


def _sentences(text: str) -> list[str]:
    # Split after . ! ? when followed by a capital or a quote; keeps "Mr. Khan" and "3.5" mostly intact.
    parts = re.split(r"(?<=[.!?])[\"”’']?\s+(?=[A-Z\"“‘])", text)
    return [s.strip() for s in parts if 6 <= len(s.split()) <= 60]


def extractive_summary(paragraphs: list[str], max_sentences: int = MAX_SENTENCES, max_words: int = MAX_WORDS) -> str:
    sentences = [s for p in paragraphs[:25] for s in _sentences(p)]
    if not sentences:
        return ""
    words = [w for w in re.findall(r"[a-z][a-z'-]+", " ".join(sentences).lower()) if w not in STOPWORDS]
    if not words:
        return " ".join(sentences[:max_sentences])
    freq = Counter(words)
    top = freq.most_common(1)[0][1]

    def score(i, s):
        tokens = [w for w in re.findall(r"[a-z][a-z'-]+", s.lower()) if w not in STOPWORDS]
        if not tokens:
            return 0.0
        base = sum(freq[w] / top for w in tokens) / (len(tokens) ** 0.5)
        return base * (1.35 if i == 0 else 1.15 if i < 3 else 1.0)  # news puts the key facts first

    ranked = sorted(range(len(sentences)), key=lambda i: score(i, sentences[i]), reverse=True)
    chosen, count = [], 0
    for i in ranked:
        n = len(sentences[i].split())
        if chosen and count + n > max_words:
            continue
        chosen.append(i)
        count += n
        if len(chosen) >= max_sentences or count >= max_words:
            break
    return " ".join(sentences[i] for i in sorted(chosen))


def summarize(url: str, fallback: str = "") -> dict:
    """{"summary": str, "kind": "summary" | "excerpt" | "none"} for a newspaper article URL."""
    if not is_paper_url(url):
        return {"summary": "", "kind": "none", "error": "not a supported newspaper link"}
    from .archive import store_summary, stored_summary

    stored = stored_summary(url)  # made before, kept with the article in the database
    if stored:
        return stored
    key = "newshub:summary:" + hashlib.sha256(url.encode()).hexdigest()
    cached = cache.get(key)
    if cached:
        return cached
    result = {"summary": "", "kind": "none"}
    html = fetch_html(url, timeout=8)
    if html:
        text = extractive_summary(_paragraphs(html))
        if text:
            result = {"summary": text, "kind": "summary"}
        else:
            soup = BeautifulSoup(html, "html.parser")
            tag = soup.find("meta", property="og:description") or soup.find("meta", attrs={"name": "description"})
            desc = clean_text(tag.get("content", ""), 400) if tag else ""
            if desc:
                result = {"summary": desc, "kind": "excerpt"}
    if result["kind"] == "none" and fallback:
        result = {"summary": clean_text(fallback, 400), "kind": "excerpt"}
    # Failed fetches are cached briefly so a broken page isn't fetched on every hover.
    cache.set(key, result, SUMMARY_CACHE_SECONDS if result["kind"] != "none" else 300)
    if result["kind"] != "none" or html:  # a real answer (or a page with nothing usable): keep it
        store_summary(url, result)
    return result
