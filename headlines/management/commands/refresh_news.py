"""Fetch the latest headlines now (run by the systemd timer every 10 minutes, or by hand).

    python manage.py refresh_news                 # refresh now, store new stories, summarise up to 30 of them
    python manage.py refresh_news --if-stale      # only if the cached headlines are older than 10 minutes
    python manage.py refresh_news --summaries 0   # don't summarise this time

Each run also deletes archived stories older than ARCHIVE_DAYS (365 by default).
"""

from django.core.management.base import BaseCommand

from headlines import archive, scraper


class Command(BaseCommand):
    help = "Fetch the latest headlines from all papers into the shared cache."

    def add_arguments(self, parser):
        parser.add_argument("--if-stale", action="store_true", help="skip if the cache is still fresh")
        parser.add_argument("--summaries", type=int, default=30,
                            help="summarise up to this many new stories (default 30; 0 = none)")

    def handle(self, *args, **opts):
        if not scraper.refresh_all(only_if_stale=opts["if_stale"]):
            self.stdout.write("Another refresh is already running; skipped.")
            return
        papers = scraper.get_snapshot().get("papers", {})
        for key, meta in scraper.active_papers().items():
            n = len(papers.get(key, {}).get("articles", []))
            self.stdout.write(f"  {meta['name']:<16} {n:3d} headlines")
        if opts["summaries"]:
            n = archive.summarize_pending(opts["summaries"])
            self.stdout.write(f"  summarised {n} new stories")
        removed = archive.prune()
        if removed:
            self.stdout.write(f"  removed {removed} stories older than {archive.archive_days()} days")
        self.stdout.write(self.style.SUCCESS("Headlines are up to date."))
