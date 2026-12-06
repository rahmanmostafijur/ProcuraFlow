import os
from collections.abc import AsyncGenerator, AsyncIterator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Settings fail closed outside development/test, so defaults must exist before app modules load.
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-key-0123456789abcdef0123456789abcdef")

from app.core.config import get_settings
from app.core.currency_data import STANDARD_CURRENCIES
from app.core.permissions import PERMISSIONS, ROLE_DESCRIPTIONS, ROLE_PERMISSIONS
from app.core.security import hash_password, pwd_context
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.currency import Currency
from app.models.inventory import InventoryTransaction
from app.models.permission import Permission
from app.models.product import Product
from app.models.role import Role
from app.models.supplier import Supplier
from app.models.user import User
from app.services.inventory_service import record_opening_balance
from app.storage import get_storage
from app.storage.local import LocalStorage
from tests.conftest_copilot import (  # noqa: F401 - fixtures used by the Copilot tests
    agent,
    agent_factory,
    copilot,
    copilot_factory,
    event_loop_policy,
)
from tests.fixture_types import AuthHeaders, MakeUser, StockMatchesLedger
from tests.invoice_helpers import Staff, make_staff

settings = get_settings()

# The cheapest bcrypt cost for this test process only: test accounts are throwaway, and full-cost hashing
# dominated the suite's run time. Production code never lowers it.
pwd_context.update(bcrypt__rounds=4)

test_engine = create_async_engine(settings.test_database_url, poolclass=NullPool)
TestSessionLocal = async_sessionmaker(bind=test_engine, expire_on_commit=False, class_=AsyncSession)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_database() -> AsyncIterator[None]:
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await test_engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def seed_currencies(setup_database: None) -> None:
    """The migration seeds the standard currencies; tests build the schema directly, so they get them here."""
    async with TestSessionLocal() as session:
        session.add_all(
            Currency(code=code, name=name, symbol=symbol, minor_units=units, is_active=active)
            for code, name, symbol, units, active in STANDARD_CURRENCIES
        )
        await session.commit()


@pytest_asyncio.fixture(autouse=True)
async def clean_tables() -> AsyncIterator[None]:
    yield
    async with test_engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(table.delete())


async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
    async with TestSessionLocal() as session:
        yield session


app.dependency_overrides[get_db] = _override_get_db


@pytest.fixture(autouse=True)
def storage(tmp_path: Path) -> Iterator[LocalStorage]:
    """Uploaded files go to a per-test directory instead of the configured storage location."""
    backend = LocalStorage(tmp_path / "uploads")
    app.dependency_overrides[get_storage] = lambda: backend
    yield backend
    app.dependency_overrides.pop(get_storage, None)


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    async with TestSessionLocal() as session:
        yield session


@pytest.fixture
def session_factory() -> async_sessionmaker[AsyncSession]:
    return TestSessionLocal


@pytest.fixture
def assert_stock_matches_ledger() -> StockMatchesLedger:
    """Check the ledger invariant: a product's stock equals the sum of its inventory movements."""

    async def _assert(product_id: int) -> None:
        async with TestSessionLocal() as session:
            stock = await session.scalar(select(Product.current_stock).where(Product.id == product_id))
            ledger_total = await session.scalar(
                select(func.coalesce(func.sum(InventoryTransaction.quantity_delta), 0)).where(
                    InventoryTransaction.product_id == product_id
                )
            )
        assert stock == ledger_total, f"product {product_id}: stock {stock} != ledger total {ledger_total}"

    return _assert


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def roles(db_session: AsyncSession) -> dict[str, Role]:
    permission_objs = {code: Permission(code=code, description=desc) for code, desc in PERMISSIONS.items()}
    db_session.add_all(permission_objs.values())
    await db_session.flush()

    role_objs: dict[str, Role] = {}
    for role_name, codes in ROLE_PERMISSIONS.items():
        role = Role(name=role_name, description=ROLE_DESCRIPTIONS.get(role_name))
        role.permissions = [permission_objs[code] for code in codes]
        db_session.add(role)
        role_objs[role_name] = role
    await db_session.commit()
    for role in role_objs.values():
        await db_session.refresh(role)
    return role_objs


@pytest_asyncio.fixture
async def make_user(db_session: AsyncSession, roles: dict[str, Role]) -> MakeUser:
    async def _make_user(email: str, role_name: str, password: str = "TestPass123!") -> User:
        user = User(
            email=email,
            full_name=f"{role_name.title()} User",
            hashed_password=hash_password(password),
            role_id=roles[role_name].id,
        )
        db_session.add(user)
        await db_session.commit()
        await db_session.refresh(user)
        return user

    return _make_user


@pytest_asyncio.fixture
async def auth_headers(client: AsyncClient, make_user: MakeUser) -> AuthHeaders:
    async def _auth_headers(role_name: str, email: str | None = None) -> dict[str, str]:
        email = email or f"{role_name}@example.com"
        await make_user(email, role_name)
        response = await client.post("/api/v1/auth/login", json={"email": email, "password": "TestPass123!"})
        token = response.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return _auth_headers


@pytest_asyncio.fixture
async def supplier(db_session: AsyncSession) -> Supplier:
    supplier_obj = Supplier(name="Test Supplier", email="supplier@example.com")
    db_session.add(supplier_obj)
    await db_session.commit()
    await db_session.refresh(supplier_obj)
    return supplier_obj


@pytest_asyncio.fixture
async def product(db_session: AsyncSession, supplier: Supplier, make_user: MakeUser) -> Product:
    # Stock is booked through the ledger like in production, so the fixture satisfies the stock invariant.
    stock_keeper = await make_user("stock-keeper@example.com", "warehouse_manager")
    product_obj = Product(sku="TEST-001", name="Test Widget", cost=10, minimum_stock=10, supplier_id=supplier.id)
    db_session.add(product_obj)
    await db_session.flush()
    await record_opening_balance(db_session, product_id=product_obj.id, quantity=50, created_by=stock_keeper.id)
    await db_session.commit()
    await db_session.refresh(product_obj)
    return product_obj


@pytest_asyncio.fixture
async def staff(auth_headers: AuthHeaders) -> Staff:
    """Signed-in purchasing, finance (two people), warehouse, viewer and admin accounts for the invoice flow."""
    return await make_staff(auth_headers)
