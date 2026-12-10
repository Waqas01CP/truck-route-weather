from rest_framework.response import Response
from rest_framework.views import APIView

from . import assessment, heatmap, payloads, places
from .routes import build_routes
from .serializers import PlacesRequestSerializer, RoutesRequestSerializer
from .timing import stage


class RoutesView(APIView):
    """POST: truck routes with drawing lines and checkpoints for every spacing."""

    def post(self, request):
        with stage(request, "validate"):
            serializer = RoutesRequestSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        body = build_routes(
            request,
            origin=(data["origin"]["lat"], data["origin"]["lon"]),
            destination=(data["destination"]["lat"], data["destination"]["lon"]),
            depart_local=data["departure"],
            load_lb=data["load_lb"],
        )
        return Response(body)


class RiskView(APIView):
    """POST: weather, levels, summaries and ranking for every spacing."""

    def post(self, request):
        with stage(request, "validate"):
            data = payloads.risk_request(request.data)
        return Response(assessment.assess(request, data["routes"], data["departure"], data["load_lb"],
                                          data["selected"], data["held"]))


class HeatmapView(APIView):
    """POST: combined risk level on 0.5 degree cells along the routes, 49 hours."""

    def post(self, request):
        with stage(request, "validate"):
            data = payloads.heatmap_request(request.data)
        return Response(heatmap.build(request, data["lines"], data["load_lb"], data["held"], data["reserve"],
                                      data["departure"]))


class PlacesView(APIView):
    """GET ?q=: up to six US places suitable as a route's origin or destination."""

    def get(self, request):
        serializer = PlacesRequestSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        with stage(request, "tomtom"):
            results = places.suggest(serializer.validated_data["q"])
        return Response({"places": results})
