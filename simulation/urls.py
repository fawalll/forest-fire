"""Rutas de la API."""
from django.urls import path

from . import views

urlpatterns = [
    path("simulations/", views.simulations_collection, name="simulations-collection"),
    path("simulations/<uuid:sim_id>/", views.simulations_detail, name="simulations-detail"),
    path("simulations/<uuid:sim_id>/step/", views.simulations_step, name="simulations-step"),
    path("weather/", views.weather_endpoint, name="weather"),
]
