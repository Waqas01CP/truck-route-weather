"""Input checks for the API. Messages are written to be shown to the driver."""
from __future__ import annotations

import math
from datetime import datetime, timedelta

from rest_framework import serializers

from . import clock, weather
from .geo import in_us

# Open-Meteo forecasts reach 16 days; a departure later than that cannot be scored.
# A local time more than this far behind UTC now is in the past in every US zone
# (the westernmost, Hawaii, is UTC-10). The exact check runs once the origin's
# offset is known from the routing response.
MAX_US_OFFSET = timedelta(hours=11)
DEPARTURE_FORMATS = ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S")


class PointSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)

    def validate(self, data):
        if not in_us(data["lat"], data["lon"]):
            raise serializers.ValidationError("This place is outside the United States.")
        return data


def parse_local_departure(value: str) -> datetime:
    for fmt in DEPARTURE_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise serializers.ValidationError(
        "Enter the departure as local date and time, for example 2026-12-11T08:00.")


class RoutesRequestSerializer(serializers.Serializer):
    origin = PointSerializer()
    destination = PointSerializer()
    departure = serializers.CharField(max_length=40)
    load_lb = serializers.FloatField()

    def validate_departure(self, value):
        local = parse_local_departure(value)
        now = clock.now_utc().replace(tzinfo=None)
        if local < now - MAX_US_OFFSET:
            raise serializers.ValidationError("The departure time is in the past.")
        if local > now + timedelta(days=weather.FORECAST_DAYS):
            raise serializers.ValidationError(
                f"The departure must be within {weather.FORECAST_DAYS} days, the reach of the weather forecast.")
        return local

    def validate_load_lb(self, value):
        if not math.isfinite(value) or value <= 0:
            raise serializers.ValidationError("The load weight must be a positive number of pounds.")
        return value

    def validate(self, data):
        o, d = data["origin"], data["destination"]
        if (o["lat"], o["lon"]) == (d["lat"], d["lon"]):
            raise serializers.ValidationError("The origin and the destination are the same place.")
        return data


class PlacesRequestSerializer(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=120, trim_whitespace=True)
