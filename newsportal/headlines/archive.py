"""The archive: every collected headline is stored in the database, with its summary, for ARCHIVE_DAYS days."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Article

log = logging.getLogger(__name__)


def archive_days() -> int:
    return int(getattr(settings, "ARCHIVE_DAYS", 365))


def _published(value: str | None):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def local_day(moment) -> "datetime.date":
    """The calendar day in the site's time zone (Pakistan), which is how the archive is organised."""
    return timezone.localtime(moment).date()


def save_articles(papers: dict) -> tuple[int, int]:
    """Stores a refresh's headlines. New links are added; known ones get last_seen (and any missing picture or brief).

    Returns (new, updated). A story keeps the day it was first seen (or published), so it doesn't move day to day.
    """
    now = timezone.now()
    rows = [(key, a) for key, block in papers.items() for a in block.get("articles", []) if a.get("link")]
    links = [a["link"] for _, a in rows]
    existing = {a.link: a for a in Article.objects.filter(link__in=links)}
    new, updated = [], []
    seen = set()
    for key, a in rows:
        link = a["link"][:600]
        if link in seen:
            continue
        seen.add(link)
        art = existing.get(link)
        if art is None:
            published = _published(a.get("published"))
            # A feed date far in the past (or future) is usually wrong; fall back to when we first saw it.
            if published and not (now - timedelta(days=3) <= published <= now + timedelta(hours=6)):
                published = None
            new.append(Article(
                paper=key, title=a["title"][:300], link=link, image_url=(a.get("image") or "")[:600],
                brief=a.get("summary") or "", published_at=published, first_seen=now, last_seen=now,
                day=local_day(published or now)))
        else:
            art.last_seen = now
            if not art.image_url and a.get("image"):
                art.image_url = a["image"][:600]
            if not art.brief and a.get("summary"):
                art.brief = a["summary"]
            updated.append(art)
    with transaction.atomic():
        Article.objects.bulk_create(new, ignore_conflicts=True)
        Article.objects.bulk_update(updated, ["last_seen", "image_url", "brief"], batch_size=200)
    return len(new), len(updated)


def store_summary(url: str, result: dict) -> None:
    """Keeps a hover summary with its article, so it's made only once and appears in the archive."""
    kind = result.get("kind") or "none"
    Article.objects.filter(link=url).update(summary=result.get("summary", ""), summary_kind=kind,
                                            summarised_at=timezone.now())


def stored_summary(url: str) -> dict | None:
    art = Article.objects.filter(link=url).only("summary", "summary_kind").first()
    if art and art.summary_kind in ("summary", "excerpt") and art.summary:
        return {"summary": art.summary, "kind": art.summary_kind}
    return None


def summarize_pending(limit: int = 30, pause: float = 1.0) -> int:
    """Summarises up to `limit` recent stories that have none yet (newest first), pausing between requests."""
    from .summarize import summarize

    since = timezone.now() - timedelta(days=2)
    todo = list(Article.objects.filter(summary_kind="", first_seen__gte=since).order_by("-first_seen")[:limit])
    for i, art in enumerate(todo):
        summarize(art.link, fallback=art.brief)
        if pause and i < len(todo) - 1:
            time.sleep(pause)
    return len(todo)


def prune() -> int:
    """Deletes stories older than the archive keeps."""
    cutoff = local_day(timezone.now()) - timedelta(days=archive_days())
    deleted, _ = Article.objects.filter(day__lt=cutoff).delete()
    return deleted


def iso_utc(struct) -> str | None:
    """feedparser's published_parsed (a UTC time.struct_time) as an ISO string."""
    if not struct:
        return None
    try:
        return datetime(*struct[:6], tzinfo=dt_timezone.utc).isoformat()
    except (TypeError, ValueError):
        return None
