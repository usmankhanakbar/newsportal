"""Tests with stand-in feeds and pages (no network): python manage.py test headlines"""

import json
import tempfile
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings

from . import scraper, summarize

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>
<item><title>Budget talks resume in Islamabad</title><link>https://www.dawn.com/news/1001/budget-talks</link>
<description>&lt;p&gt;Finance ministry officials met lenders on Monday.&lt;/p&gt;</description>
<enclosure url="https://i.dawn.com/large/1001.jpg" type="image/jpeg"/></item>
<item><title>Bad link should be dropped</title><link>javascript:alert(1)</link></item>
<item><title>Rain expected across Punjab this week</title><link>https://www.dawn.com/news/1002/rain</link>
<description>The Met Office forecast heavy rain.</description></item>
</channel></rss>"""

LIST_HTML = """<html><body>
<div class="card"><img data-src="//cdn.thenews.com.pk/a.jpg"><h2><a href="/print/1-cricket">Pakistan name squad for the series</a></h2>
<p>The selectors announced a fifteen-member squad.</p></div>
<div class="card"><h2><a href="/print/2-power">Power tariff decision deferred again</a></h2><p>Short</p></div>
<h2><a href="/x">tiny</a></h2>
</body></html>"""

ARTICLE_HTML = """<html><head><meta property="og:description" content="Publisher description."></head><body>
<nav><p>Home | World | Sport | Business | Opinion | Subscribe to our newsletter today please</p></nav>
<div class="story__content">
<p>The federal government on Monday approved a plan to expand solar power in public schools across the country.</p>
<p>Under the plan, about 12,000 schools will receive rooftop solar panels over the next two years, officials said.</p>
<p>The education minister said the solar panels would cut electricity bills and keep classrooms running during outages.</p>
<p>Critics questioned how the government would pay for maintenance of the panels once the first phase ends.</p>
<p>Follow us on Facebook and Twitter for the latest updates and download the app.</p>
</div></body></html>"""


def fake_get(url, headers=None, timeout=None):
    resp = mock.Mock()
    resp.raise_for_status = mock.Mock()
    if url.startswith("https://www.dawn.com/feeds"):
        resp.content = RSS.encode()
        resp.text = RSS
    elif "thenews.com.pk/today" in url:
        resp.text = LIST_HTML
    elif "/news/" in url or "/print/" in url:
        resp.text = ARTICLE_HTML
    else:
        resp.text = ""
        resp.content = b""
    return resp


def stand_in_papers():
    return {
        key: {**meta, "fetcher": (lambda k=key, m=meta: [
            {"title": f"{m['name']} story {i} about the national budget", "link": f"https://www.{m['domains'][0]}/news/{k}-{i}",
             "image": "" if i % 2 else f"https://img.{m['domains'][0]}/{i}.jpg", "summary": f"Brief {i}."}
            for i in range(12)])}
        for key, meta in scraper.PAPERS.items()
    }


TMP = tempfile.mkdtemp()


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": TMP + "/c"}},
    NEWS_LOCK_FILE=TMP + "/refresh.lock",
)
class ScraperTests(TestCase):
    def setUp(self):
        cache.clear()

    @mock.patch("headlines.scraper.requests.get", side_effect=fake_get)
    def test_rss_drops_unsafe_links_and_keeps_images(self, _):
        arts = scraper.fetch_rss(["https://www.dawn.com/feeds/home"])
        self.assertEqual([a["title"] for a in arts], ["Budget talks resume in Islamabad", "Rain expected across Punjab this week"])
        self.assertEqual(arts[0]["image"], "https://i.dawn.com/large/1001.jpg")
        self.assertEqual(arts[0]["summary"], "Finance ministry officials met lenders on Monday.")

    @mock.patch("headlines.scraper.requests.get", side_effect=fake_get)
    def test_list_page_parsing(self, _):
        arts = scraper.parse_article_links(scraper.fetch_html("https://www.thenews.com.pk/today"), ["h2 a[href]"],
                                           "https://www.thenews.com.pk/")
        self.assertEqual(len(arts), 2)  # "tiny" is too short to be a headline
        self.assertEqual(arts[0]["link"], "https://www.thenews.com.pk/print/1-cricket")
        self.assertEqual(arts[0]["image"], "https://cdn.thenews.com.pk/a.jpg")

    def test_refresh_fills_the_shared_cache_and_keeps_old_lists(self):
        papers = stand_in_papers()
        with mock.patch.dict(scraper.PAPERS, papers):
            self.assertTrue(scraper.refresh_all())
            snap = scraper.get_snapshot()
            self.assertEqual(set(snap["papers"]), set(scraper.PAPERS))
            self.assertEqual(len(snap["papers"]["dawn"]["articles"]), 12)
            papers["dawn"]["fetcher"] = lambda: []  # Dawn's site fails next time
            scraper.refresh_all()
            self.assertEqual(len(scraper.get_snapshot()["papers"]["dawn"]["articles"]), 12)

    def test_only_one_refresh_at_a_time(self):
        import fcntl
        with open(scraper._lock_path(), "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertFalse(scraper.refresh_all())

    def test_paper_url_check(self):
        ok = ["https://www.dawn.com/news/1", "https://tribune.com.pk/story/2", "http://e.thenews.com.pk/x"]
        bad = ["https://evil.com/?u=dawn.com", "https://dawn.com.evil.com/", "javascript:alert(1)", "file:///etc/passwd",
               "https://127.0.0.1/", "ftp://dawn.com/x", ""]
        self.assertTrue(all(scraper.is_paper_url(u) for u in ok))
        self.assertFalse(any(scraper.is_paper_url(u) for u in bad))


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": TMP + "/c2"}},
    NEWS_LOCK_FILE=TMP + "/refresh2.lock",
)
class SummaryTests(TestCase):
    def setUp(self):
        cache.clear()

    @mock.patch("headlines.scraper.requests.get", side_effect=fake_get)
    def test_extractive_summary(self, get):
        out = summarize.summarize("https://www.dawn.com/news/1001/solar")
        self.assertEqual(out["kind"], "summary")
        self.assertIn("solar", out["summary"])
        self.assertNotIn("Facebook", out["summary"])  # junk lines are skipped
        self.assertLessEqual(len(out["summary"].split()), summarize.MAX_WORDS + 25)
        self.assertLessEqual(out["summary"].count(". ") + 1, summarize.MAX_SENTENCES)
        summarize.summarize("https://www.dawn.com/news/1001/solar")
        self.assertEqual(get.call_count, 1)  # cached

    def test_summary_api_refuses_other_sites(self):
        for url in ["https://example.com/a", "http://169.254.169.254/latest", "javascript:alert(1)"]:
            r = self.client.get("/api/summary/", {"url": url})
            self.assertEqual(r.status_code, 400)

    @mock.patch("headlines.scraper.requests.get", side_effect=fake_get)
    def test_summary_api(self, _):
        r = self.client.get("/api/summary/", {"url": "https://www.dawn.com/news/1001/solar"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["kind"], "summary")

    @mock.patch("headlines.summarize.fetch_html", return_value=None)
    def test_falls_back_to_the_brief(self, _):
        out = summarize.summarize("https://www.dawn.com/news/9", fallback="The publisher’s brief.")
        self.assertEqual(out, {"summary": "The publisher’s brief.", "kind": "excerpt"})


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": TMP + "/c3"}},
    NEWS_LOCK_FILE=TMP + "/refresh3.lock",
    ADSENSE_SLOT_SIDEBAR_TOP="1234567890", ADSENSE_SLOT_SIDEBAR_STICKY="",
)
@mock.patch.dict("os.environ", {"NEWSHUB_NO_BACKGROUND_REFRESH": "1"})
class PageTests(TestCase):
    def setUp(self):
        cache.clear()

    def fill(self):
        with mock.patch.dict(scraper.PAPERS, stand_in_papers()):
            scraper.refresh_all()

    def test_daily_api_says_loading_until_the_first_refresh(self):
        r = self.client.get("/api/daily/dawn/")
        self.assertEqual(r.json()["loading"], True)
        self.fill()
        r = self.client.get("/api/daily/dawn/")
        self.assertEqual((r.json()["loading"], len(r.json()["articles"])), (False, 12))
        self.assertEqual(self.client.get("/api/daily/nope/").status_code, 404)

    def test_pages(self):
        self.fill()
        for url in ["/", "/daily/", "/dawn/", "/thenews/", "/tribune/", "/dailytimes/", "/thenation/", "/about/",
                    "/privacy/", "/contact/", "/terms/"]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
        home = self.client.get("/").content.decode()
        self.assertIn('data-url="https://www.dawn.com/news/dawn-0"', home)  # hover summaries hook
        self.assertIn('data-ad-slot="1234567890"', home)                    # the sidebar ad
        self.assertEqual(home.count('class="adsbygoogle"'), 1)               # the sticky slot isn't set: not shown
        self.assertIn("adssettings.google.com", self.client.get("/privacy/").content.decode())

    def test_ads_only_in_the_sidebar(self):
        self.fill()
        html = self.client.get("/").content.decode()
        main = html.split('<main', 1)[1].split('</main>', 1)[0]
        self.assertNotIn("adsbygoogle", main)

    def test_loading_page_before_first_refresh(self):
        self.assertIn("Fetching today’s headlines", self.client.get("/").content.decode())

    def test_seo_files(self):
        sitemap = self.client.get("/sitemap.xml").content.decode()
        self.assertIn("<loc>http://testserver/daily/</loc>", sitemap)
        self.assertNotIn("dawn.com", sitemap)
        self.assertIn("pub-3802548798997279", self.client.get("/ads.txt").content.decode())
        self.assertIn("Sitemap: http://testserver/sitemap.xml", self.client.get("/robots.txt").content.decode())

    def test_404_and_article_page(self):
        self.assertEqual(self.client.get("/missing/").status_code, 404)
        self.assertEqual(self.client.get("/article/", {"url": "https://evil.com/"}).status_code, 404)
        self.assertEqual(self.client.get("/article/", {"url": "https://www.dawn.com/news/1", "title": "T"}).status_code, 200)

    def test_refresh_endpoint_is_staff_only(self):
        self.assertEqual(self.client.get("/refresh/").status_code, 404)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": TMP + "/c4"}},
    NEWS_LOCK_FILE=TMP + "/refresh4.lock",
)
@mock.patch.dict("os.environ", {"NEWSHUB_NO_BACKGROUND_REFRESH": "1"})
class SalesTests(TestCase):
    def setUp(self):
        from datetime import timedelta

        from django.utils import timezone

        from .models import Deal, Store
        cache.clear()
        self.daraz = Store.objects.get(slug="daraz")      # seeded by the migration
        self.priceoye = Store.objects.get(slug="priceoye")
        now = timezone.now()
        Deal.objects.create(store=self.daraz, title="Air fryer 5L", url="https://s.daraz.pk/aff1", price=14999,
                            original_price=19999, category="home", ends_at=now + timedelta(hours=5))
        Deal.objects.create(store=self.priceoye, title="Phone 128GB", url="https://priceoye.pk/p/1", price=54999,
                            category="phones", is_affiliate=False)
        Deal.objects.create(store=self.daraz, title="Expired kettle", url="https://s.daraz.pk/old", price=999,
                            ends_at=now - timedelta(hours=1))

    def test_live_deals_and_filters(self):
        html = self.client.get("/sales/").content.decode()
        self.assertIn("Air fryer 5L", html)
        self.assertIn("Phone 128GB", html)
        self.assertNotIn("Expired kettle", html)
        self.assertIn("−25%", html)                      # 14,999 vs 19,999
        self.assertIn("Rs 14,999", html)
        self.assertIn('rel="sponsored noopener"', html)  # affiliate links are marked for Google
        self.assertIn("Some links on this page are affiliate links", html)
        only = self.client.get("/sales/", {"store": "priceoye"}).content.decode()
        self.assertIn("Phone 128GB", only)
        self.assertNotIn("Air fryer 5L", only)
        self.assertNotIn(">Naheed<", html)               # stores without live deals aren't offered as filters

    def test_empty_state(self):
        from .models import Deal
        Deal.objects.all().delete()
        self.assertIn("No sales are listed right now", self.client.get("/sales/").content.decode())

    def test_csv_import(self):
        import io

        from django.core.management import call_command

        from .models import Deal
        path = TMP + "/deals.csv"
        with open(path, "w", encoding="utf-8") as f:
            f.write("store,title,url,price,original_price,category,ends_at\n"
                    "Daraz,Blender,https://s.daraz.pk/aff2,\"Rs. 6,499\",\"8,999\",home,2099-01-05\n"
                    "Naheed,Basmati rice 5kg,https://www.naheed.pk/rice,2350,,grocery,\n"
                    "Daraz,Bad link,javascript:alert(1),100,,other,\n")
        out, err = io.StringIO(), io.StringIO()
        call_command("import_deals", path, stdout=out, stderr=err)
        self.assertIn("Imported 2 new", out.getvalue())
        self.assertIn("line 4", err.getvalue())
        self.assertEqual(Deal.objects.get(title="Blender").price, 6499)
        call_command("import_deals", path, stdout=io.StringIO(), stderr=io.StringIO())  # same rows update, not duplicate
        self.assertEqual(Deal.objects.filter(title="Blender").count(), 1)

    def test_banner_and_nav(self):
        html = self.client.get("/sales/").content.decode()
        self.assertIn('class="banner"', html)
        self.assertIn('href="/sales/" aria-current="page">Latest Sales', html)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": TMP + "/c5"}},
    NEWS_LOCK_FILE=TMP + "/refresh5.lock", ARCHIVE_DAYS=365,
)
@mock.patch.dict("os.environ", {"NEWSHUB_NO_BACKGROUND_REFRESH": "1"})
class ArchiveTests(TestCase):
    def setUp(self):
        cache.clear()

    def fill(self):
        with mock.patch.dict(scraper.PAPERS, stand_in_papers()):
            scraper.refresh_all()

    def test_refresh_stores_articles_once(self):
        from .models import Article
        self.fill()
        self.assertEqual(Article.objects.count(), 12 * len(scraper.PAPERS))  # every paper x 12
        self.fill()                                    # the same stories again: no duplicates
        self.assertEqual(Article.objects.count(), 12 * len(scraper.PAPERS))
        a = Article.objects.get(link="https://www.dawn.com/news/dawn-3")
        self.assertEqual((a.paper, a.brief), ("dawn", "Brief 3."))

    @mock.patch("headlines.scraper.requests.get", side_effect=fake_get)
    def test_rss_publication_date_sets_the_day(self, _):
        from datetime import datetime, timedelta, timezone as tz

        from django.utils import timezone

        from . import archive
        from .models import Article
        when = timezone.now() - timedelta(hours=20)
        archive.save_articles({"dawn": {"articles": [
            {"title": "Feed-dated story", "link": "https://www.dawn.com/news/9", "image": "", "summary": "",
             "published": when.isoformat()},
            {"title": "Bogus old date", "link": "https://www.dawn.com/news/10", "image": "", "summary": "",
             "published": datetime(2001, 1, 1, tzinfo=tz.utc).isoformat()}]}})
        self.assertEqual(Article.objects.get(link__endswith="/9").day, archive.local_day(when))
        self.assertEqual(Article.objects.get(link__endswith="/10").day, archive.local_day(timezone.now()))

    @mock.patch("headlines.scraper.requests.get", side_effect=fake_get)
    def test_summaries_are_stored_and_reused(self, get):
        from . import archive
        from .models import Article
        self.fill()
        url = "https://www.dawn.com/news/dawn-0"
        r = self.client.get("/api/summary/", {"url": url})
        self.assertEqual(r.json()["kind"], "summary")
        art = Article.objects.get(link=url)
        self.assertEqual(art.summary_kind, "summary")
        self.assertIn("solar", art.summary)
        cache.clear()                                 # even with the cache gone, the database answers
        calls = get.call_count
        self.assertEqual(self.client.get("/api/summary/", {"url": url}).json()["summary"], art.summary)
        self.assertEqual(get.call_count, calls)
        n = archive.summarize_pending(limit=5, pause=0)  # the background job fills in the rest
        self.assertEqual(n, 5)
        self.assertEqual(Article.objects.exclude(summary_kind="").count(), 6)

    def test_archive_pages(self):
        from . import archive
        from django.utils import timezone
        self.fill()
        today = archive.local_day(timezone.now())
        html = self.client.get("/archive/").content.decode()
        self.assertIn(f'href="/archive/{today.year}/{today.month}/{today.day}/"', html)
        day = self.client.get(f"/archive/{today.year}/{today.month}/{today.day}/")
        self.assertEqual(day.status_code, 200)
        body = day.content.decode()
        self.assertIn(f"{12 * len(scraper.PAPERS)} stories from that day", body)
        self.assertIn("Brief 0.", body)               # the text is shown on the page, not only on hover
        self.assertEqual(self.client.get("/archive/2001/1/1/").status_code, 404)
        self.assertEqual(self.client.get("/archive/2026/2/30/").status_code, 404)
        hits = self.client.get("/archive/", {"q": "Daily Times story 4"}).content.decode()
        self.assertIn("1 result for", hits)
        self.assertIn(f"/archive/{today.year}/{today.month}/{today.day}/", self.client.get("/sitemap.xml").content.decode())

    def test_prune_removes_stories_older_than_a_year(self):
        from datetime import timedelta

        from django.utils import timezone

        from . import archive
        from .models import Article
        self.fill()
        old = archive.local_day(timezone.now()) - timedelta(days=400)
        Article.objects.filter(paper="nation").update(day=old)
        self.assertEqual(archive.prune(), 12)
        self.assertFalse(Article.objects.filter(paper="nation").exists())

    def test_refresh_command(self):
        import io

        from django.core.management import call_command
        out = io.StringIO()
        with mock.patch.dict(scraper.PAPERS, stand_in_papers()), \
             mock.patch("headlines.archive.summarize_pending", return_value=3):
            call_command("refresh_news", stdout=out)
        self.assertIn("summarised 3 new stories", out.getvalue())


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": TMP + "/c6"}},
    NEWS_LOCK_FILE=TMP + "/refresh6.lock", OLLAMA_URL="http://127.0.0.1:11434/api/chat", OLLAMA_MODEL="moonlight",
    ASSISTANT_PER_MINUTE=50,
)
@mock.patch.dict("os.environ", {"NEWSHUB_NO_BACKGROUND_REFRESH": "1"})
class AssistantTests(TestCase):
    def setUp(self):
        from datetime import timedelta

        from django.utils import timezone

        from . import archive
        from .models import Article, Deal, Store
        cache.clear()
        today = archive.local_day(timezone.now())
        self.yesterday = today - timedelta(days=1)
        Article.objects.create(paper="dawn", title="Senate passes budget after long debate", link="https://www.dawn.com/news/b1",
                               summary="The Senate approved the federal budget on Monday.", summary_kind="summary", day=today)
        Article.objects.create(paper="tribune", title="Heavy rain expected in Karachi", link="https://tribune.com.pk/story/r1",
                               brief="The Met Office forecast rain.", day=self.yesterday)
        Article.objects.create(paper="nation", title="Cricket squad announced", link="https://www.nation.com.pk/c1",
                               day=today - timedelta(days=40))
        Deal.objects.create(store=Store.objects.get(slug="priceoye"), title="Phone 128GB", url="https://priceoye.pk/p1",
                            price=54999, original_price=61999, category="phones")
        Deal.objects.create(store=Store.objects.get(slug="daraz"), title="Air fryer 5L", url="https://s.daraz.pk/a1",
                            price=14999, category="home")

    def ask(self, message, history=None):
        return self.client.post("/api/assistant/", data=json.dumps({"message": message, "history": history or []}),
                                content_type="application/json")

    def fake_ollama(self, reply="The Senate passed the budget [S1]."):
        resp = mock.Mock()
        resp.raise_for_status = mock.Mock()
        resp.json.return_value = {"message": {"content": reply}}
        return mock.patch("headlines.assistant.requests.post", return_value=resp)

    def test_news_question_uses_the_archive_and_the_model(self):
        with self.fake_ollama() as post:
            data = self.ask("What happened with the budget?").json()
        self.assertEqual(data["source"], "model")
        self.assertEqual([s["title"] for s in data["stories"]], ["Senate passes budget after long debate"])
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["model"], "moonlight")
        self.assertIn("[S1] Dawn", sent["messages"][-1]["content"])  # the model sees only the found stories
        self.assertIn("ONLY from the numbered", sent["messages"][0]["content"])

    def test_dates(self):
        with self.fake_ollama("Rain was expected [S1]."):
            data = self.ask("What was the news yesterday?").json()
        self.assertEqual([s["title"] for s in data["stories"]], ["Heavy rain expected in Karachi"])
        from datetime import date

        from . import assistant
        today = date(2026, 12, 25)
        self.assertEqual(assistant._date_range("news on 12 December", today), (date(2026, 12, 12),) * 2)
        self.assertEqual(assistant._date_range("what happened March 3rd", today), (date(2026, 3, 3),) * 2)
        self.assertEqual(assistant._date_range("in November", today)[0], date(2026, 11, 1))
        self.assertIsNone(assistant._date_range("May I help you", today))

    def test_shopping_question_shows_deals_not_news(self):
        with self.fake_ollama("PriceOye has a phone for Rs 54,999 [D1]."):
            data = self.ask("Show me phones under Rs 60,000").json()
        self.assertEqual([d["title"] for d in data["deals"]], ["Phone 128GB"])
        self.assertEqual(data["deals"][0]["off"], 11)
        self.assertEqual(data["stories"], [])

    def test_off_topic_is_declined_without_calling_the_model(self):
        with mock.patch("headlines.assistant.requests.post") as post:
            data = self.ask("Write me a poem about quantum physics").json()
        post.assert_not_called()
        self.assertIn("I can only help with the news on NewsHub", data["reply"])
        self.assertEqual((data["stories"], data["deals"]), ([], []))

    def test_greeting(self):
        self.assertIn("Hello!", self.ask("hi").json()["reply"])

    def test_works_when_ollama_is_down(self):
        import requests as rq
        with mock.patch("headlines.assistant.requests.post", side_effect=rq.ConnectionError("down")):
            data = self.ask("budget news").json()
        self.assertEqual(data["source"], "search")
        self.assertIn("I found 1 story", data["reply"])
        self.assertEqual(len(data["stories"]), 1)

    def test_rate_limit_and_bad_input(self):
        with override_settings(ASSISTANT_PER_MINUTE=2), self.fake_ollama():
            self.assertEqual(self.ask("budget").status_code, 200)
            self.assertEqual(self.ask("budget").status_code, 200)
            self.assertEqual(self.ask("budget").status_code, 429)
        cache.clear()
        r = self.client.post("/api/assistant/", data="not json", content_type="application/json")
        self.assertIn("I can help with", r.json()["reply"])
        self.assertEqual(self.client.get("/api/assistant/").status_code, 405)

    def test_page_has_the_assistant(self):
        html = self.client.get("/sales/").content.decode()
        self.assertIn('id="assist-launcher"', html)
        self.assertIn("May I help you?", html)
        self.assertIn("headlines/assistant.js", html)
        self.assertIn("headlines/backdrop.svg", html)
        main = html.split("<main", 1)[1].split("</main>", 1)[0]
        self.assertIn('id="assist-results"', main)        # results open in the main panel
        aside = html.split("<aside", 1)[1].split("</aside>", 1)[0]
        self.assertIn('id="assist"', aside)               # the chat sits in the right column


def _test_date_only_questions_mix_the_papers(self):
    from .models import Article
    for i in range(10):
        Article.objects.create(paper="nation", title=f"Nation story {i}", link=f"https://www.nation.com.pk/y{i}",
                               day=self.yesterday)
    with self.fake_ollama("ok"):
        data = self.ask("What happened yesterday?").json()
    self.assertEqual(data["stories"][0]["paper"], "Express Tribune")  # not ten Nation stories in a row
    self.assertEqual(len({s["paper"] for s in data["stories"]}), 2)


AssistantTests.test_date_only_questions_mix_the_papers = _test_date_only_questions_mix_the_papers


def _test_blocked_paper_is_hidden_but_its_page_still_works(self):
    papers = stand_in_papers()
    papers["dawn"] = {**papers["dawn"], "fetcher": lambda: []}  # e.g. Cloudflare refuses the server
    with mock.patch.dict(scraper.PAPERS, papers):
        scraper.refresh_all()
    home = self.client.get("/").content.decode()
    self.assertNotIn('id="h-dawn"', home)          # no empty Dawn section on the front page
    self.assertIn('id="h-tribune"', home)
    self.assertNotIn('href="/dawn/"', home)         # and no Dawn link in the nav
    self.assertIn('href="/tribune/"', home)
    self.assertEqual(self.client.get("/dawn/").status_code, 200)   # old links still open, with the "no stories" note
    self.assertEqual(self.client.get("/api/daily/dawn/").json()["articles"], [])


def _test_skipped_papers_are_not_fetched(self):
    calls = []
    papers = stand_in_papers()
    papers["the_news"] = {**papers["the_news"], "fetcher": lambda: calls.append(1) or []}
    with self.settings(NEWSHUB_SKIP_PAPERS=["the_news"]), mock.patch.dict(scraper.PAPERS, papers):
        scraper.refresh_all()
        self.assertEqual(calls, [])
        self.assertNotIn("the_news", scraper.get_snapshot()["papers"])
        self.assertNotIn('href="/thenews/"', self.client.get("/").content.decode())


PageTests.test_blocked_paper_is_hidden_but_its_page_still_works = _test_blocked_paper_is_hidden_but_its_page_still_works
PageTests.test_skipped_papers_are_not_fetched = _test_skipped_papers_are_not_fetched


def _test_dawn_and_the_news_are_off_by_default(self):
    from django.conf import settings as live
    self.assertEqual(sorted(live.NEWSHUB_SKIP_PAPERS), [])   # the tests below switch every paper on
    with self.settings(NEWSHUB_SKIP_PAPERS=["dawn", "the_news"]):
        self.assertEqual(list(scraper.active_papers()),
                         ["brecorder", "pakistan_today", "tribune", "daily_times", "nation"])


PageTests.test_dawn_and_the_news_are_off_by_default = _test_dawn_and_the_news_are_off_by_default

# The tests use stand-ins for every paper, including the ones production switches off.
for _cls in (ScraperTests, SummaryTests, PageTests, SalesTests, ArchiveTests, AssistantTests):
    override_settings(NEWSHUB_SKIP_PAPERS=[])(_cls)


class PakistanTodayTests(TestCase):
    def test_front_page_stories_only(self):
        html = """<html><body>
          <h2><a href="https://www.pakistantoday.com.pk/2026/12/25/suicide-bombing-tears-through-bara-funeral">
              22 killed as suicide bombing tears through Bara funeral gathering</a></h2>
          <h3><a href="/2026/12/24/opposition-leaders-seek-urgent-meeting">Opposition leaders seek urgent meeting with Imran Khan</a></h3>
          <h3><a href="https://www.pakistantoday.com.pk/category/national">National news section page</a></h3>
          <h4><a href="https://profit.pakistantoday.com.pk/2026/12/25/x">Profit story on another subdomain here</a></h4>
        </body></html>"""
        with mock.patch.object(scraper, "fetch_html", return_value=html), \
             mock.patch.object(scraper, "enrich_articles", side_effect=lambda a: a):
            links = [a["link"] for a in scraper.get_pakistan_today()]
        self.assertEqual(links, [
            "https://www.pakistantoday.com.pk/2026/12/25/suicide-bombing-tears-through-bara-funeral",
            "https://www.pakistantoday.com.pk/2026/12/24/opposition-leaders-seek-urgent-meeting"])
