"""Operational URLs. Outside /api/, so they are not rate limited. Keep them off public ingress."""

from django.urls import path

from common import health

urlpatterns = [
    path("healthz/live", health.live),
    path("healthz/ready", health.ready),
    path("metrics", health.metrics),
]
