from django.conf import settings


def site(request):
    """AdSense and site settings for every template (see settings.py / .env)."""
    slots = {"top": settings.ADSENSE_SLOT_SIDEBAR_TOP, "sticky": settings.ADSENSE_SLOT_SIDEBAR_STICKY}
    from . import __version__
    return {
        "VERSION": "v" + __version__,
        "SITE_NAME": settings.SITE_NAME,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "ADSENSE_CLIENT": settings.ADSENSE_CLIENT,
        "ADSENSE_SLOTS": slots,
        # Placeholder boxes show where ads go while developing or before the slot IDs are set.
        "ADS_PLACEHOLDERS": settings.DEBUG,
    }
