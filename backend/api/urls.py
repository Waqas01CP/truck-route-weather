from django.urls import path

from .views import HeatmapView, PlacesView, RiskView, RoutesView

urlpatterns = [
    path("routes", RoutesView.as_view(), name="routes"),
    path("places", PlacesView.as_view(), name="places"),
    path("risk", RiskView.as_view(), name="risk"),
    path("heatmap", HeatmapView.as_view(), name="heatmap"),
]
