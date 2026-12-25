"""Settings for NewsHub (newsportal).

Production values are the defaults. Anything secret or machine-specific goes in a `.env` file next to manage.py
(never committed; see .env.example). On your laptop, put DJANGO_DEBUG=True in that .env.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env(path):
    """Minimal .env reader: KEY=value lines; values already set in the environment win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env(BASE_DIR / ".env")


def env(name, default=""):
    return os.environ.get(name, default)


def env_list(name, default=""):
    return [x.strip() for x in env(name, default).split(",") if x.strip()]


DEBUG = env("DJANGO_DEBUG", "False").lower() in ("1", "true", "yes")
SECRET_KEY = env("DJANGO_SECRET_KEY") or (
    # Only for development: production must set DJANGO_SECRET_KEY in .env
    "django-insecure-dev-only-change-me" if DEBUG else ""
)
if not SECRET_KEY:
    raise RuntimeError("Set DJANGO_SECRET_KEY in .env (python3 -c \"import secrets; print(secrets.token_urlsafe(50))\")")

SITE_DOMAIN = env("SITE_DOMAIN", "newshub.taleemhasilkaro.online")
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", f"{SITE_DOMAIN},localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", f"https://{SITE_DOMAIN}")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "headlines",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "newsportal.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "headlines" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "headlines.context_processors.site",
            ],
        },
    },
]

WSGI_APPLICATION = "newsportal.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# Shared by all Gunicorn workers, so the headlines and summaries are the same whichever worker answers.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": BASE_DIR / ".newscache",
        "TIMEOUT": 60 * 60 * 24,
        "OPTIONS": {"MAX_ENTRIES": 20000},
    }
}
NEWS_REFRESH_SECONDS = int(env("NEWS_REFRESH_SECONDS", "600"))
ARCHIVE_DAYS = int(env("ARCHIVE_DAYS", "365"))  # how long stories stay in the archive

# The chat assistant (Ollama). Moonlight needs ~12 GB of free RAM; set OLLAMA_MODEL=llama3.2 on a smaller VPS.
# Papers not to fetch, e.g. "dawn,the_news" when their sites block the server's IP address
# (default dawn,the_news; set it to "none" to fetch every paper)
NEWSHUB_SKIP_PAPERS = env_list("NEWSHUB_SKIP_PAPERS", "dawn,the_news")

OLLAMA_URL = env("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
OLLAMA_MODEL = env("OLLAMA_MODEL", "fauxpaslife/Moonlight-16B-A3B-Instruct")
OLLAMA_TIMEOUT = int(env("OLLAMA_TIMEOUT", "90"))
ASSISTANT_PER_MINUTE = int(env("ASSISTANT_PER_MINUTE", "12"))  # questions per visitor per minute

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Karachi"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# HTTPS behind nginx (nginx redirects http -> https; don't also set SECURE_SSL_REDIRECT)
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "3600"))
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

# ---------------------------------------------------------------------------------------------------------------------
# Site and Google AdSense
# ---------------------------------------------------------------------------------------------------------------------
SITE_NAME = env("SITE_NAME", "NewsHub")
CONTACT_EMAIL = env("CONTACT_EMAIL", "contact@taleemhasilkaro.online")
ADSENSE_CLIENT = env("ADSENSE_CLIENT", "ca-pub-3802548798997279")
# Ad unit IDs from AdSense -> Ads -> By ad unit (numbers only). Empty = that unit isn't shown.
ADSENSE_SLOT_SIDEBAR_TOP = env("ADSENSE_SLOT_SIDEBAR_TOP")
ADSENSE_SLOT_SIDEBAR_STICKY = env("ADSENSE_SLOT_SIDEBAR_STICKY")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"headlines": {"handlers": ["console"], "level": "INFO"}},
}

SALES_DARAZ_KEYWORDS = [k.strip() for k in os.environ.get(
    "SALES_DARAZ_KEYWORDS", "laptop,mobile,earbuds,smart watch"
).split(",") if k.strip()]

SALES_PRICEOYE_URLS = [u.strip() for u in os.environ.get(
    "SALES_PRICEOYE_URLS", "https://priceoye.pk/mobiles,https://priceoye.pk/earbuds"
).split(",") if u.strip()]
