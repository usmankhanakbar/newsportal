from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html

from .models import Article, Deal, Store


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "website", "position", "is_active", "live_deals")
    list_editable = ("position", "is_active")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)

    @admin.display(description="Live deals")
    def live_deals(self, obj):
        return Deal.objects.live().filter(store=obj).count()


@admin.register(Deal)
class DealAdmin(admin.ModelAdmin):
    list_display = ("thumb", "title", "store", "category", "price", "original_price", "off", "ends_at", "featured",
                    "is_active")
    list_display_links = ("thumb", "title")
    list_editable = ("featured", "is_active")
    list_filter = ("store", "category", "is_active", "featured", "is_affiliate")
    search_fields = ("title", "note")
    date_hierarchy = "created_at"
    actions = ["end_now", "duplicate"]
    fieldsets = [
        (None, {"fields": ("store", "title", "url", "image_url", "category")}),
        ("Price (PKR)", {"fields": ("price", "original_price", "note")}),
        ("When", {"fields": ("starts_at", "ends_at")}),
        ("Display", {"fields": ("featured", "is_active", "is_affiliate")}),
    ]

    @admin.display(description="")
    def thumb(self, obj):
        if not obj.image_url:
            return "–"
        return format_html('<img src="{}" style="width:48px;height:48px;object-fit:cover;border-radius:2px" '
                           'referrerpolicy="no-referrer">', obj.image_url)

    @admin.display(description="% off")
    def off(self, obj):
        return f"{obj.percent_off}%" if obj.percent_off else "–"

    @admin.action(description="End the selected deals now")
    def end_now(self, request, queryset):
        n = queryset.update(ends_at=timezone.now())
        self.message_user(request, f"Ended {n} deals.")

    @admin.action(description="Duplicate the selected deals")
    def duplicate(self, request, queryset):
        for deal in queryset:
            deal.pk = None
            deal.title = f"{deal.title} (copy)"
            deal.save()
        self.message_user(request, f"Duplicated {queryset.count()} deals.")


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    """The archive. Edit a summary here if it reads badly; delete a story a publisher asks you to remove."""
    list_display = ("title", "paper", "day", "summary_kind", "first_seen")
    list_filter = ("paper", "summary_kind", "day")
    search_fields = ("title", "summary", "brief")
    date_hierarchy = "day"
    readonly_fields = ("link", "first_seen", "last_seen", "published_at", "summarised_at")
    fields = ("title", "paper", "day", "link", "image_url", "brief", "summary", "summary_kind", "published_at",
              "first_seen", "last_seen", "summarised_at")
