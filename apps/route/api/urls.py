from django.urls import path

from apps.route.api import views

urlpatterns = [
    path("api/route/get-plan", views.get_plan, name="get-plan"),
    path("api/route/get-map", views.get_map, name="get-map"),
]
