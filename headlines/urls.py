from django.urls import path

from . import views

urlpatterns = [
    path("", views.home_view, name="home"),
    path("daily/", views.daily_view, name="daily"),
    path("sales/", views.sales_view, name="sales"),
    path("archive/", views.archive_view, name="archive"),
    path("archive/<int:year>/<int:month>/<int:day>/", views.archive_day_view, name="archive_day"),
    path("brecorder/", views.brecorder_view, name="brecorder"),
    path("pakistantoday/", views.pakistantoday_view, name="pakistantoday"),
    path("dawn/", views.dawn_view, name="dawn"),
    path("thenews/", views.thenews_view, name="thenews"),
    path("thenation/", views.thenation_view, name="thenation"),
    path("dailytimes/", views.dailytimes_view, name="dailytimes"),
    path("tribune/", views.tribune_view, name="tribune"),

    # Pages AdSense reviewers look for
    path("about/", views.about_view, name="about"),
    path("privacy/", views.privacy_view, name="privacy"),
    path("contact/", views.contact_view, name="contact"),
    path("terms/", views.terms_view, name="terms"),

    # SEO
    path("sitemap.xml", views.sitemap_xml, name="sitemap"),
    path("robots.txt", views.robots_txt, name="robots"),
    path("ads.txt", views.ads_txt, name="ads_txt"),
    path("article/", views.article_detail, name="article_detail"),
    path("refresh/", views.force_refresh, name="force_refresh"),

    # JSON for the page's scripts
    path("api/daily/<str:paper>/", views.daily_paper_json, name="daily_paper_json"),
    path("api/summary/", views.summary_json, name="summary_json"),
    path("api/assistant/", views.assistant_json, name="assistant_json"),
]
