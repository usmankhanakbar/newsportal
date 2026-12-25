"""Latest Sales: stores and deals you add in the admin (or import from an affiliate programme's product feed).

Deals aren't scraped: store terms such as Daraz's forbid automated collection. Use each store's own affiliate links
(e.g. the Daraz Affiliate Program) as the deal URL, so clicks can earn you a commission.
"""

from django.db import models
from django.utils import timezone


class Store(models.Model):
    KINDS = [
        ("marketplace", "Marketplace"),
        ("electronics", "Electronics & phones"),
        ("grocery", "Grocery"),
        ("fashion", "Fashion"),
        ("other", "Other"),
    ]
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=80, unique=True)
    website = models.URLField(blank=True)
    kind = models.CharField(max_length=20, choices=KINDS, default="marketplace")
    position = models.PositiveIntegerField(default=0, help_text="Lower numbers come first in the store filter.")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "name"]

    def __str__(self):
        return self.name


class DealQuerySet(models.QuerySet):
    def live(self):
        now = timezone.now()
        return (self.filter(is_active=True, store__is_active=True)
                .filter(models.Q(starts_at__isnull=True) | models.Q(starts_at__lte=now))
                .filter(models.Q(ends_at__isnull=True) | models.Q(ends_at__gt=now)))


class Deal(models.Model):
    CATEGORIES = [
        ("phones", "Phones & tablets"),
        ("electronics", "Electronics"),
        ("home", "Home & kitchen"),
        ("grocery", "Grocery"),
        ("fashion", "Fashion"),
        ("beauty", "Beauty & health"),
        ("other", "Other"),
    ]
    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name="deals")
    title = models.CharField(max_length=200)
    url = models.URLField(max_length=600, help_text="Your affiliate link, or the product page.")
    image_url = models.URLField(max_length=600, blank=True)
    category = models.CharField(max_length=20, choices=CATEGORIES, default="other")
    price = models.DecimalField(max_digits=10, decimal_places=0, help_text="Sale price in PKR.")
    original_price = models.DecimalField(max_digits=10, decimal_places=0, null=True, blank=True,
                                         help_text="Price before the sale, in PKR (for the % off badge).")
    note = models.CharField(max_length=160, blank=True, help_text="Optional: voucher code, bank offer, delivery note.")
    is_affiliate = models.BooleanField(default=True, help_text="Tick if the link earns you a commission.")
    featured = models.BooleanField(default=False, help_text="Featured deals come first.")
    is_active = models.BooleanField(default=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True, help_text="The deal disappears after this time.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = DealQuerySet.as_manager()

    class Meta:
        ordering = ["-featured", "-created_at"]
        indexes = [models.Index(fields=["is_active", "ends_at"])]

    def __str__(self):
        return f"{self.title} ({self.store})"

    @property
    def percent_off(self):
        if self.original_price and self.original_price > self.price > 0:
            return int(round((1 - self.price / self.original_price) * 100))
        return 0

    @property
    def ends_soon(self):
        return bool(self.ends_at and self.ends_at - timezone.now() < timezone.timedelta(hours=24))


class Article(models.Model):
    """Every headline NewsHub has collected, kept for the archive (ARCHIVE_DAYS, a year by default).

    `brief` is the publisher's own description from the feed; `summary` is NewsHub's 2–3 sentence summary, made the
    first time someone opens the hover card or by refresh_news in the background.
    """

    SUMMARY_KINDS = [("", "Not summarised yet"), ("summary", "Key sentences"), ("excerpt", "Publisher description"),
                     ("none", "No summary available")]
    paper = models.CharField(max_length=20, db_index=True)
    title = models.CharField(max_length=300)
    link = models.URLField(max_length=600, unique=True)
    image_url = models.URLField(max_length=600, blank=True)
    brief = models.TextField(blank=True)
    summary = models.TextField(blank=True)
    summary_kind = models.CharField(max_length=10, choices=SUMMARY_KINDS, blank=True, default="")
    summarised_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True, help_text="From the feed, when the paper gives it.")
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)
    day = models.DateField(db_index=True, help_text="The archive day (Pakistan time) the story belongs to.")

    class Meta:
        ordering = ["-first_seen"]
        indexes = [models.Index(fields=["day", "paper"])]

    def __str__(self):
        return self.title

    @property
    def text(self):
        """The best text to show: NewsHub's summary, else the publisher's brief."""
        return self.summary if self.summary_kind in ("summary", "excerpt") and self.summary else self.brief
