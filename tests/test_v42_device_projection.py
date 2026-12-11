from dataclasses import dataclass
from http import HTTPStatus
from unittest.mock import AsyncMock, Mock

import pytest
from adaptix.load_error import LoadError

from annetbox.base.models import PagingResponse
from annetbox.v42.client_async import NetboxV42 as AsyncNetboxV42
from annetbox.v42.client_sync import NetboxV42 as SyncNetboxV42
from annetbox.v42.models import EntityWithSlug


@dataclass
class InventoryDevice:
    id: int
    name: str
    role: EntityWithSlug
    tenant: EntityWithSlug | None


@dataclass
class DeviceId:
    id: int


@pytest.mark.asyncio
async def test_device_projection_on_every_page(monkeypatch):
    role = EntityWithSlug(3, "Switch", "Switch", "/device-roles/3/", "switch")
    role_json = {
        "id": role.id,
        "name": role.name,
        "display": role.display,
        "url": role.url,
        "slug": role.slug,
    }

    def response(device_id, next_page):
        return Mock(
            ok=True,
            status=HTTPStatus.OK,
            release=AsyncMock(),
            json=AsyncMock(return_value={
                "count": 2,
                "previous": None,
                "next": next_page,
                "results": [{
                    "id": device_id,
                    "name": f"switch{device_id}",
                    "role": role_json,
                    "tenant": None,
                }],
            }),
        )

    next_page = "https://netbox.example/api/dcim/devices/?limit=1&offset=1"
    request = AsyncMock(
        side_effect=[response(1, next_page), response(2, None)],
    )
    client = AsyncNetboxV42("https://netbox.example")
    monkeypatch.setattr(client, "do_request", request)
    try:
        page = await client.dcim_all_devices(
            model=InventoryDevice,
            fields="id,name,role,tenant",
            exclude_config_context=True,
            name__isw=["switch"],
            page_size=1,
        )
    finally:
        await client.close()

    assert page == PagingResponse(
        next=None, previous=None, count=2,
        results=[
            InventoryDevice(1, "switch1", role, None),
            InventoryDevice(2, "switch2", role, None),
        ],
    )
    for offset, call in enumerate(request.await_args_list):
        http_request, = call.args
        assert http_request.url == "dcim/devices/"
        assert http_request.query_params == {
            "fields": "id,name,role,tenant",
            "exclude": "config_context",
            "name__isw": ["switch"],
            "limit": 1,
            "offset": offset,
        }


def test_device_projection_decodes_page_with_the_selected_model(monkeypatch):
    client = SyncNetboxV42("https://netbox.example")
    request = Mock(return_value=Mock(
        ok=True,
        status_code=HTTPStatus.OK,
        json=Mock(return_value={
            "count": 1, "previous": None, "next": None, "results": [{"id": 7}],
        }),
    ))
    monkeypatch.setattr(client, "do_request", request)

    page = client.dcim_devices(
        model=DeviceId, exclude_config_context=True,
    )
    assert page.results == [DeviceId(7)]
    http_request, = request.call_args.args
    assert http_request.query_params["exclude"] == "config_context"
    assert "model" not in http_request.query_params
    with pytest.raises(LoadError):
        client.dcim_devices(model=InventoryDevice, fields="id")


def test_device_projection_requires_model_before_requesting(monkeypatch):
    client = SyncNetboxV42("https://netbox.example")
    request = Mock()
    monkeypatch.setattr(client, "do_request", request)

    with pytest.raises(ValueError, match="A response model is required"):
        client.dcim_devices(fields="id")
    with pytest.raises(ValueError, match="A response model is required"):
        client.dcim_all_devices(exclude_config_context=True)
    request.assert_not_called()
