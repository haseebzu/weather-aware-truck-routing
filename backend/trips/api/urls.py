from django.urls import path

from trips.api import views

urlpatterns = [
    path("health", views.HealthView.as_view()),
    path("geocode", views.GeocodeView.as_view()),
    path("trips/plan", views.PlanTripView.as_view()),
    path("trips/analyze", views.AnalyzeTripView.as_view()),
]
