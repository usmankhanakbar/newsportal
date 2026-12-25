"""Import deals from a CSV file, e.g. a product feed exported from an affiliate programme.

    python manage.py import_deals deals.csv
    python manage.py import_deals deals.csv --ends 2027-01-05      # every row ends then, unless it has its own ends_at

Columns (header row required; only store, title, url and price are needed):
    store, title, url, price, original_price, image_url, category, note, ends_at, featured
`store` is the store's name or slug (created if new); `category` one of: phones, electronics, home, grocery, fashion,
beauty, other; dates as 2027-01-05 or 2027-01-05 23:59. Rows with the same store and url update the existing deal.
"""

import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.utils.text import slugify

from headlines.models import Deal, Store

CATEGORIES = {c for c, _ in Deal.CATEGORIES}


def _price(text):
    text = (text or "").replace("Rs.", "").replace("Rs", "").replace("PKR", "").replace(",", "").strip()
    if not text:
        return None
    try:
        return Decimal(text).quantize(Decimal("1"))
    except InvalidOperation:
        raise ValueError(f"not a price: {text!r}")


def _when(text):
    text = (text or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            value = datetime.strptime(text, fmt)
            if fmt == "%Y-%m-%d":
                value = value.replace(hour=23, minute=59)
            return timezone.make_aware(value)
        except ValueError:
            pass
    raise ValueError(f"not a date: {text!r}")


class Command(BaseCommand):
    help = "Import deals from a CSV file."

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--ends", default="", help="default end date for rows without ends_at (YYYY-MM-DD)")

    def handle(self, *args, **opts):
        default_end = _when(opts["ends"]) if opts["ends"] else None
        try:
            handle = open(opts["file"], newline="", encoding="utf-8-sig")
        except OSError as exc:
            raise CommandError(exc)
        created = updated = 0
        errors = []
        with handle:
            for line, row in enumerate(csv.DictReader(handle), start=2):
                row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
                try:
                    if not all(row.get(k) for k in ("store", "title", "url", "price")):
                        raise ValueError("store, title, url and price are required")
                    if not row["url"].startswith(("https://", "http://")):
                        raise ValueError("url must start with https://")
                    if row.get("image_url") and not row["image_url"].startswith(("https://", "http://")):
                        raise ValueError("image_url must start with https://")
                    store = (Store.objects.filter(slug=slugify(row["store"])).first()
                             or Store.objects.filter(name__iexact=row["store"]).first()
                             or Store.objects.create(name=row["store"], slug=slugify(row["store"])))
                    category = row.get("category", "other").lower() or "other"
                    if category not in CATEGORIES:
                        raise ValueError(f"unknown category {category!r}")
                    _, is_new = Deal.objects.update_or_create(
                        store=store, url=row["url"],
                        defaults={
                            "title": row["title"][:200],
                            "price": _price(row["price"]),
                            "original_price": _price(row.get("original_price")),
                            "image_url": row.get("image_url", ""),
                            "category": category,
                            "note": row.get("note", "")[:160],
                            "ends_at": _when(row.get("ends_at")) or default_end,
                            "featured": row.get("featured", "").lower() in ("1", "yes", "true"),
                            "is_active": True,
                        })
                    created += is_new
                    updated += not is_new
                except ValueError as exc:
                    errors.append(f"line {line}: {exc}")
        for e in errors[:20]:
            self.stderr.write(e)
        self.stdout.write(self.style.SUCCESS(f"Imported {created} new and updated {updated} deals"
                                             + (f"; {len(errors)} rows skipped" if errors else "") + "."))
