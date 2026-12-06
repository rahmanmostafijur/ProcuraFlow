"""Test data and calls for the purchasing agent: an approved purchase request with known catalog prices.

The world is small and exact so every expected figure can be checked by hand:

* widget: Dear Supplies at 10.0000 (5 days) and Cheap Parts at 9.0000 (9 days); the request asks for 10 at an estimate
  of 12.00, so the cheapest price wins: 10 x 9.00 = 90.00 from Cheap Parts.
* bolt: only Dear Supplies, at 4.0000; 5 x 4.00 = 20.00.

Total 110.00 against an estimate of 145.00, a saving of 35.00, in two orders.
"""

from dataclasses import dataclass
from typing import Any

from httpx import AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.product import Product
from app.models.supplier import Supplier
from tests.fixture_types import AuthHeaders
from tests.flow_helpers import API

RUNS = f"{API}/copilot/agent/runs"
REQUESTS = f"{API}/purchase-requests"
CATALOG = f"{API}/catalog-items"

CHEAP_WIDGET_PRICE = "9.0000"
DEAR_WIDGET_PRICE = "10.0000"
BOLT_PRICE = "4.0000"
Headers = dict[str, str]


@dataclass
class World:
    officer: Headers
    manager: Headers
    requester: Headers
    department: Headers
    request: dict[str, Any]
    dear: Supplier
    cheap: Supplier
    widget: Product
    bolt: Product
    catalog: dict[str, int]

    @property
    def request_id(self) -> int:
        return int(self.request["id"])


async def add_catalog_item(
    client: AsyncClient, headers: Headers, supplier: Supplier, product: Product, price: str, lead: int, **extra: Any
) -> int:
    response = await client.post(
        CATALOG,
        json={
            "product_id": product.id,
            "supplier_id": supplier.id,
            "contract_price": price,
            "lead_time_days": lead,
            **extra,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


async def make_world(
    client: AsyncClient,
    auth_headers: AuthHeaders,
    db: AsyncSession,
    *,
    cost_centre_id: int | None = None,
    approved: bool = True,
) -> World:
    dear = Supplier(name="Dear Supplies", email="dear@example.com")
    cheap = Supplier(name="Cheap Parts", email="cheap@example.com")
    db.add_all([dear, cheap])
    await db.flush()
    widget = Product(sku="WID-1", name="Widget", cost=8, minimum_stock=1, supplier_id=dear.id)
    bolt = Product(sku="BLT-1", name="Bolt", cost=3, minimum_stock=1, supplier_id=dear.id)
    db.add_all([widget, bolt])
    await db.commit()

    manager = await auth_headers("procurement_manager")
    officer = await auth_headers("purchasing_officer")
    requester = await auth_headers("employee")
    department = await auth_headers("department_manager")
    catalog = {
        "widget_dear": await add_catalog_item(client, manager, dear, widget, DEAR_WIDGET_PRICE, 5),
        "widget_cheap": await add_catalog_item(client, manager, cheap, widget, CHEAP_WIDGET_PRICE, 9),
        "bolt_dear": await add_catalog_item(client, manager, dear, bolt, BOLT_PRICE, 3),
    }
    payload: dict[str, Any] = {
        "title": "Widgets and bolts",
        "lines": [
            {"description": "Widgets", "quantity": 10, "estimated_unit_price": "12.00", "product_id": widget.id},
            {"description": "Bolts", "quantity": 5, "estimated_unit_price": "5.00", "product_id": bolt.id},
        ],
    }
    if cost_centre_id is not None:
        payload["cost_centre_id"] = cost_centre_id
    created = (await client.post(REQUESTS, json=payload, headers=requester)).json()
    request = created
    if approved:
        submitted = await client.post(f"{REQUESTS}/{created['id']}/submit", headers=requester)
        assert submitted.status_code == 200, submitted.text
        decided = await client.post(f"{REQUESTS}/{created['id']}/approve", headers=department)
        assert decided.status_code == 200, decided.text
        request = decided.json()
    return World(officer, manager, requester, department, request, dear, cheap, widget, bolt, catalog)


async def start_run(client: AsyncClient, headers: Headers, request_id: int) -> Response:
    return await client.post(RUNS, json={"purchase_request_id": request_id}, headers=headers)


async def approve_run(client: AsyncClient, headers: Headers, run_id: int, comment: str | None = None) -> Response:
    return await client.post(f"{RUNS}/{run_id}/approve", json={"comment": comment}, headers=headers)


async def reject_run(client: AsyncClient, headers: Headers, run_id: int, comment: str | None = None) -> Response:
    return await client.post(f"{RUNS}/{run_id}/reject", json={"comment": comment}, headers=headers)
