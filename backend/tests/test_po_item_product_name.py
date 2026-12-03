"""Order lines carry the product's name, so screens do not have to show a bare product id."""

from typing import Any

from httpx import AsyncClient

from app.models.product import Product
from app.models.supplier import Supplier
from tests.fixture_types import AuthHeaders

PO_URL = "/api/v1/purchase-orders"


async def _create_draft(
    client: AsyncClient, headers: dict[str, str], supplier: Supplier, product: Product
) -> dict[str, Any]:
    payload = {"supplier_id": supplier.id, "items": [{"product_id": product.id, "quantity": 4, "unit_price": "10.00"}]}
    response = await client.post(PO_URL, json=payload, headers=headers)
    assert response.status_code == 201
    body: dict[str, Any] = response.json()
    return body


def _names(order: dict[str, Any]) -> list[str]:
    return [item["product_name"] for item in order["items"]]


async def test_create_and_read_return_the_product_name(
    client: AsyncClient, auth_headers: AuthHeaders, supplier: Supplier, product: Product
) -> None:
    headers = await auth_headers("procurement_manager")

    created = await _create_draft(client, headers, supplier, product)
    fetched = (await client.get(f"{PO_URL}/{created['id']}", headers=headers)).json()
    listed = (await client.get(PO_URL, headers=headers)).json()["items"]

    assert _names(created) == ["Test Widget"]
    assert _names(fetched) == ["Test Widget"]
    assert _names(listed[0]) == ["Test Widget"]


async def test_the_name_is_returned_after_an_edit_and_after_every_transition(
    client: AsyncClient, auth_headers: AuthHeaders, supplier: Supplier, product: Product
) -> None:
    headers = await auth_headers("admin")
    approver_headers = await auth_headers("procurement_manager")
    po = await _create_draft(client, headers, supplier, product)
    po_url = f"{PO_URL}/{po['id']}"

    edited = await client.patch(
        po_url, json={"items": [{"product_id": product.id, "quantity": 6, "unit_price": "10.00"}]}, headers=headers
    )
    assert edited.status_code == 200
    assert _names(edited.json()) == ["Test Widget"]

    for action in ("submit", "approve", "order"):
        action_headers = approver_headers if action == "approve" else headers
        response = await client.post(f"{po_url}/{action}", headers=action_headers)
        assert response.status_code == 200
        assert _names(response.json()) == ["Test Widget"], action

    received = await client.post(
        f"{po_url}/receive", json={"items": [{"product_id": product.id, "quantity": 6}]}, headers=headers
    )
    assert received.status_code == 200
    assert _names(received.json()) == ["Test Widget"]


async def test_a_renamed_product_shows_its_current_name(
    client: AsyncClient, auth_headers: AuthHeaders, supplier: Supplier, product: Product
) -> None:
    headers = await auth_headers("admin")
    po = await _create_draft(client, headers, supplier, product)

    renamed = await client.patch(f"/api/v1/products/{product.id}", json={"name": "Renamed Widget"}, headers=headers)
    assert renamed.status_code == 200
    fetched = (await client.get(f"{PO_URL}/{po['id']}", headers=headers)).json()

    assert _names(fetched) == ["Renamed Widget"]
