from django.urls import path

from .views import PlacesView, RoutesView

urlpatterns = [
    path("routes", RoutesView.as_view(), name="routes"),
    path("places", PlacesView.as_view(), name="places"),
]
