from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("headlines.urls")),
]

handler404 = "headlines.views.page_not_found"
