from typing import Any
from urllib.parse import urlencode

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from apps.route.api.errors import api_errors
from apps.route.api.presenter import plan_data
from apps.route.api.serializers import PlanQuerySerializer
from apps.route.core.runtime import runtime
from apps.route.services.plan_trip import PlanQuery, plan_trip
from common.errors import InvalidRequestError
from common.http import ok_response


def _parse(request: HttpRequest) -> PlanQuery:
    serializer = PlanQuerySerializer(data=request.GET.dict())
    if not serializer.is_valid():
        details = "; ".join(f"{name}: {errors[0]}" for name, errors in serializer.errors.items())
        raise InvalidRequestError(details)
    return PlanQuery(**serializer.validated_data)


async def _plan_data(request: HttpRequest) -> dict[str, Any]:
    query = _parse(request)
    places, index, router = await runtime.dependencies()
    result = await plan_trip(query, places=places, index=index, router=router)
    return plan_data(result)


def _map_url(request: HttpRequest) -> str:
    """The map page for the same request fields."""
    fields = PlanQuerySerializer().fields
    params = {name: value for name, value in request.GET.dict().items() if name in fields}
    return f"{reverse('get-map')}?{urlencode(params, safe=',')}"


@require_GET
@api_errors
async def get_plan(request: HttpRequest) -> HttpResponse:
    data = await _plan_data(request)
    data["map_url"] = _map_url(request)
    return ok_response(data)


@require_GET
@api_errors
async def get_map(request: HttpRequest) -> HttpResponse:
    """An HTML page that draws the plan. Errors are the same as get_plan."""
    plan = await _plan_data(request)
    return render(request, "map.html", {"plan": plan})
