from django.db import migrations

STORES = [
    ("Daraz", "daraz", "https://www.daraz.pk/", "marketplace", 1),
    ("PriceOye", "priceoye", "https://priceoye.pk/", "electronics", 2),
    ("Naheed", "naheed", "https://www.naheed.pk/", "grocery", 3),
    ("Imtiaz", "imtiaz", "https://shop.imtiaz.com.pk/", "grocery", 4),
    ("Metro Online", "metro-online", "https://www.metro-online.pk/", "grocery", 5),
]


def seed(apps, schema_editor):
    Store = apps.get_model("headlines", "Store")
    for name, slug, website, kind, position in STORES:
        Store.objects.get_or_create(slug=slug, defaults={"name": name, "website": website, "kind": kind,
                                                         "position": position})


class Migration(migrations.Migration):
    dependencies = [("headlines", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
