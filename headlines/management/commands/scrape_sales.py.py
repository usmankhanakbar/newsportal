from django.core.management.base import BaseCommand

from headlines.sales_scraper import scrape_all


class Command(BaseCommand):
    help = "Scrape sale deals from Daraz, PriceOye and other Pakistani stores."

    def add_arguments(self, parser):
        parser.add_argument(
            "--only",
            choices=["daraz", "priceoye"],
            help="Scrape only one store.",
        )

    def handle(self, *args, **options):
        if options["only"] == "daraz":
            from headlines.sales_scraper import DARAZ_KEYWORDS, fetch_daraz_deals, save_deals
            total = 0
            for kw in DARAZ_KEYWORDS:
                deals = fetch_daraz_deals(kw)
                total += save_deals(deals, f"daraz:{kw}")
            self.stdout.write(self.style.SUCCESS(f"Daraz: {total} deals saved"))
        elif options["only"] == "priceoye":
            from headlines.sales_scraper import PRICEOYE_URLS, fetch_priceoye_deals, save_deals
            total = 0
            for url in PRICEOYE_URLS:
                deals = fetch_priceoye_deals(url)
                total += save_deals(deals, f"priceoye:{url}")
            self.stdout.write(self.style.SUCCESS(f"PriceOye: {total} deals saved"))
        else:
            results = scrape_all()
            self.stdout.write(self.style.SUCCESS(f"Scrape complete: {results}"))