"""One error shape for every failure the client can see:

    {"error": {"code": "...", "message": "...", "fields": {...}}}

`message` is written for the driver; `fields` appears only for input errors.
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import ParseError, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


class ApiError(Exception):
    def __init__(self, message: str, code: str = "invalid_input",
                 status_code: int = status.HTTP_400_BAD_REQUEST):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


def _first_message(detail) -> str:
    if isinstance(detail, dict):
        for key, value in detail.items():
            inner = _first_message(value)
            if inner:
                return inner if key == "non_field_errors" else f"{key}: {inner}"
    if isinstance(detail, list):
        for value in detail:
            inner = _first_message(value)
            if inner:
                return inner
    return str(detail) if detail else ""


def exception_handler(exc, context):
    if isinstance(exc, ApiError):
        return Response({"error": {"code": exc.code, "message": exc.message}}, status=exc.status_code)
    if isinstance(exc, ParseError):
        return Response({"error": {"code": "invalid_input", "message": "The request is not valid JSON."}},
                        status=status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, ValidationError):
        return Response({"error": {"code": "invalid_input", "message": _first_message(exc.detail),
                                   "fields": exc.detail}}, status=status.HTTP_400_BAD_REQUEST)
    response = drf_exception_handler(exc, context)
    if response is not None:
        detail = response.data.get("detail", "") if isinstance(response.data, dict) else response.data
        response.data = {"error": {"code": getattr(exc, "default_code", "error"), "message": str(detail)}}
    return response
