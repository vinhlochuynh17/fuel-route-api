from django.urls import include, path

urlpatterns = [
    path("", include("common.urls")),
    path("", include("apps.route.api.urls")),
]
