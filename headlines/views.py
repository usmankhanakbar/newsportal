import calendar
from datetime import date, datetime, timedelta, timezone

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.html import escape
from django.views.decorators.cache import cache_control
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import scraper
from .models import Article, Deal, Store
from .summarize import summarize


def _updated_label(updated):
    if not updated:
        return ""
    return datetime.fromtimestamp(updated, tz=timezone.utc).strftime("%d %b %Y, %H:%M UTC")


def _common(papers, updated):
    """Context every page uses: the nav, the sidebar's latest headlines and the ticker."""
    latest = []  # round-robin across the papers: each one's newest, then each one's second, ...
    for i in range(3):
        latest += [{**p["articles"][i], "paper": p["name"]} for p in papers.values() if len(p["articles"]) > i]
    return {
        "papers": papers,
        "nav_papers": [{"name": p["name"], "url_name": p["url_name"]} for p in papers.values()],
        "ticker": latest[:12],
        "sidebar_latest": latest[:8],
        "updated": _updated_label(updated),
        "loading": not any(p["articles"] for p in papers.values()),
    }


@require_GET
def home_view(request):
    papers, updated = scraper.papers_for_display()
    sections = [{**p, "lead": p["articles"][:1], "rest": p["articles"][1:6]} for p in papers.values()]
    top = [{**p["articles"][0], "paper": p["name"]} for p in papers.values() if p["articles"]]
    top = sorted(top, key=lambda a: not a.get("image"))[:4]  # lead stories with pictures first
    return render(request, "home.html", {**_common(papers, updated), "sections": sections, "top_stories": top})


def _paper_view(request, key):
    papers, updated = scraper.papers_for_display()
    paper = papers.get(key) or scraper.paper_entry(key)  # hidden from the nav when empty, but the page still works
    return render(request, "paper.html", {**_common(papers, updated), "paper": paper, "newspaper": paper["name"],
                                          "headlines": paper["articles"]})


def brecorder_view(request):
    return _paper_view(request, "brecorder")


def pakistantoday_view(request):
    return _paper_view(request, "pakistan_today")


def dawn_view(request):
    return _paper_view(request, "dawn")


def thenews_view(request):
    return _paper_view(request, "the_news")


def tribune_view(request):
    return _paper_view(request, "tribune")


def dailytimes_view(request):
    return _paper_view(request, "daily_times")


def thenation_view(request):
    return _paper_view(request, "nation")


@require_GET
def daily_paper_json(request, paper):
    """The full list for one paper (Daily News tabs). {"loading": true} while the first refresh is still running."""
    if paper not in scraper.PAPERS:
        return JsonResponse({"articles": [], "error": "unknown paper"}, status=404)
    papers, updated = scraper.papers_for_display()
    entry = papers.get(paper) or scraper.paper_entry(paper)
    return JsonResponse({"name": entry["name"], "articles": entry["articles"],
                         "loading": not entry["articles"] and not updated, "updated": _updated_label(updated)})


@require_GET
@cache_control(public=True, max_age=3600)
def summary_json(request):
    """A short summary of one article for the hover card. Only the newspapers' own links are fetched."""
    url = request.GET.get("url", "")
    if not scraper.is_paper_url(url):
        return JsonResponse({"summary": "", "kind": "none", "error": "unsupported link"}, status=400)
    return JsonResponse(summarize(url, fallback=request.GET.get("fallback", "")[:600]))


@require_GET
def force_refresh(request):
    """Staff only: refresh now (visit /refresh/ while signed in to the admin)."""
    if not request.user.is_staff:
        raise Http404
    started = scraper.refresh_all()
    return JsonResponse({"status": "refreshed" if started else "a refresh is already running"})


@require_GET
def daily_view(request):
    papers, updated = scraper.papers_for_display()
    return render(request, "daily.html", {**_common(papers, updated), "newspaper": "Daily News"})


def _static_page(template, title):
    @require_GET
    def view(request):
        papers, updated = scraper.papers_for_display()
        return render(request, template, {**_common(papers, updated), "page_title": title})
    return view


about_view = _static_page("about.html", "About NewsHub")
privacy_view = _static_page("privacy.html", "Privacy Policy")
contact_view = _static_page("contact.html", "Contact")
terms_view = _static_page("terms.html", "Terms & Disclaimer")


@require_GET
def sales_view(request):
    """Latest Sales: live deals, filterable by store and category (deals are added in the admin or by import_deals)."""
    papers, updated = scraper.papers_for_display()
    live = Deal.objects.live().select_related("store")
    stores = [s for s in Store.objects.filter(is_active=True) if live.filter(store=s).exists()]
    categories = [(c, label) for c, label in Deal.CATEGORIES if live.filter(category=c).exists()]
    store = request.GET.get("store", "")
    category = request.GET.get("category", "")
    deals = live
    if store:
        deals = deals.filter(store__slug=store)
    if category:
        deals = deals.filter(category=category)
    paginator = Paginator(deals, 24)
    page = paginator.get_page(request.GET.get("page"))
    return render(request, "sales.html", {
        **_common(papers, updated), "newspaper": "Latest Sales", "page": page, "deals": page.object_list,
        "stores": stores, "categories": categories, "store": store, "category": category,
        "any_deals": live.exists(),
    })


@csrf_exempt  # read-only: it changes nothing, so there is nothing for a forged request to do
@require_POST
def assistant_json(request):
    """The chat assistant. Body: {"message": str, "history": [{"role", "content"}, ...]}."""
    from django.core.cache import cache as dj_cache

    from . import assistant
    ip = request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR", "")
    key = f"newshub:assist-rate:{ip}"
    count = dj_cache.get(key, 0)
    if count >= settings.ASSISTANT_PER_MINUTE:
        return JsonResponse({"reply": "You’re asking faster than I can answer. Please wait a minute and try again.",
                             "stories": [], "deals": [], "source": "limit"}, status=429)
    dj_cache.set(key, count + 1, 60)
    message, history = assistant.parse_body(request.body)
    return JsonResponse(assistant.answer(message, history))


# ---------------------------------------------------------------------------------------------------------------------
# Archive
# ---------------------------------------------------------------------------------------------------------------------


def _archive_range():
    from .archive import archive_days, local_day
    from django.utils import timezone as dj_tz
    today = local_day(dj_tz.now())
    return today - timedelta(days=archive_days()), today


@require_GET
def archive_view(request):
    """The past year, a month at a time: each day with stories links to its page. ?q= searches the archive."""
    papers, updated = scraper.papers_for_display()
    first, today = _archive_range()
    counts = dict(Article.objects.filter(day__gte=first).values_list("day").annotate(n=Count("id")).values_list(
        "day", "n"))
    months = []
    y, m = today.year, today.month
    while (y, m) >= (first.year, first.month):
        weeks = []
        for week in calendar.Calendar(firstweekday=0).monthdatescalendar(y, m):
            weeks.append([{"date": d, "in_month": d.month == m, "count": counts.get(d, 0)} for d in week])
        total = sum(n for d, n in counts.items() if d.year == y and d.month == m)
        if total or (y, m) == (today.year, today.month):
            months.append({"label": date(y, m, 1).strftime("%B %Y"), "weeks": weeks, "total": total})
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)

    q = request.GET.get("q", "").strip()[:100]
    results = None
    if q:
        hits = Article.objects.filter(day__gte=first).filter(
            Q(title__icontains=q) | Q(summary__icontains=q) | Q(brief__icontains=q)).order_by("-day", "-first_seen")
        results = Paginator(hits, 40).get_page(request.GET.get("page"))
        for a in results.object_list:
            a.paper_name = scraper.PAPERS.get(a.paper, {}).get("name", a.paper)
    return render(request, "archive.html", {
        **_common(papers, updated), "newspaper": "Archive", "months": months, "q": q, "results": results,
        "total": sum(counts.values()), "first": first,
    })


@require_GET
def archive_day_view(request, year, month, day):
    papers, updated = scraper.papers_for_display()
    try:
        the_day = date(year, month, day)
    except ValueError:
        raise Http404
    first, today = _archive_range()
    stories = list(Article.objects.filter(day=the_day).order_by("first_seen"))
    if not (first <= the_day <= today) or not stories:
        raise Http404
    sections = []
    for key, meta in scraper.PAPERS.items():
        items = [a for a in stories if a.paper == key]
        if items:
            sections.append({"key": key, "name": meta["name"], "url_name": meta["url_name"], "articles": items})
    prev_day = Article.objects.filter(day__lt=the_day, day__gte=first).order_by("-day").values_list("day", flat=True).first()
    next_day = Article.objects.filter(day__gt=the_day).order_by("day").values_list("day", flat=True).first()
    return render(request, "archive_day.html", {
        **_common(papers, updated), "newspaper": "Archive", "the_day": the_day, "sections": sections,
        "count": len(stories), "prev_day": prev_day, "next_day": next_day,
    })


# ---------------------------------------------------------------------------------------------------------------------
# SEO
# ---------------------------------------------------------------------------------------------------------------------


@require_GET
def sitemap_xml(request):
    """Your own pages (a sitemap may only list URLs on your domain, not the newspapers')."""
    site = request.build_absolute_uri("/").rstrip("/")
    names = ["home", "daily", "sales", *[m["url_name"] for m in scraper.PAPERS.values()], "about", "privacy",
             "contact", "terms"]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    rows = []
    for name in names:
        freq, prio = ("hourly", "1.0") if name in ("home", "daily", "sales") or name in [
            m["url_name"] for m in scraper.PAPERS.values()] else ("monthly", "0.3")
        rows.append(f"  <url><loc>{escape(site + reverse(name))}</loc><lastmod>{now}</lastmod>"
                    f"<changefreq>{freq}</changefreq><priority>{prio}</priority></url>")
    rows.append(f"  <url><loc>{escape(site + reverse('archive'))}</loc><changefreq>daily</changefreq>"
                "<priority>0.6</priority></url>")
    first, _ = _archive_range()
    for d in Article.objects.filter(day__gte=first).values_list("day", flat=True).distinct().order_by("-day"):
        loc = site + reverse("archive_day", args=[d.year, d.month, d.day])
        rows.append(f"  <url><loc>{escape(loc)}</loc><lastmod>{d.isoformat()}</lastmod>"
                    "<changefreq>monthly</changefreq><priority>0.5</priority></url>")
    body = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(rows) + "\n</urlset>")
    return HttpResponse(body, content_type="application/xml")


@require_GET
def robots_txt(request):
    site = request.build_absolute_uri("/").rstrip("/")
    lines = ["User-agent: *", "Allow: /", "Disallow: /admin/", "Disallow: /refresh/", "Disallow: /api/",
             "Disallow: /article/", "", f"Sitemap: {site}/sitemap.xml"]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")


@require_GET
def ads_txt(request):
    pub = settings.ADSENSE_CLIENT.replace("ca-", "")
    return HttpResponse(f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n", content_type="text/plain")


@require_GET
def article_detail(request):
    """Old preview page: kept so existing links work, but only for the newspapers' own links, and never indexed."""
    url = request.GET.get("url", "")
    if not scraper.is_paper_url(url):
        raise Http404
    papers, updated = scraper.papers_for_display()
    return render(request, "article.html", {
        **_common(papers, updated),
        "title": request.GET.get("title", "")[:300],
        "url": url,
        "image": scraper.safe_url(request.GET.get("image", "")),
        "summary": request.GET.get("summary", "")[:600],
    })


def page_not_found(request, exception):
    papers, updated = scraper.papers_for_display()
    return render(request, "404.html", _common(papers, updated), status=404)
