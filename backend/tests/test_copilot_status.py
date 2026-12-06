"""GET /copilot/status: what the app shows depends on it, so it must follow the switch and the signed-in role."""

import subprocess
import sys

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.role import Role
from app.models.supplier import Supplier
from tests.conftest_copilot import CopilotEnv
from tests.fixture_types import AuthHeaders
from tests.flow_helpers import API
from tests.portal_helpers import supplier_login

STATUS = f"{API}/copilot/status"

NOTHING = {
    "enabled": False,
    "can_ask": False,
    "can_manage_documents": False,
    "can_run_agent": False,
    "can_approve_agent": False,
}


async def test_the_status_says_nothing_is_allowed_while_the_copilot_is_off(
    client: AsyncClient, auth_headers: AuthHeaders
) -> None:
    response = await client.get(STATUS, headers=await auth_headers("admin"))

    assert response.status_code == 200
    assert response.json() == NOTHING


async def test_the_status_needs_a_signed_in_user(client: AsyncClient, copilot: CopilotEnv) -> None:
    assert (await client.get(STATUS)).status_code == 401


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("admin", (True, True, True, True)),
        ("procurement_manager", (True, True, True, True)),
        ("purchasing_officer", (True, False, True, True)),
        ("finance", (True, False, False, False)),
        ("employee", (False, False, False, False)),
        ("viewer", (False, False, False, False)),
    ],
)
async def test_the_status_follows_the_role_when_the_copilot_is_on(
    client: AsyncClient,
    auth_headers: AuthHeaders,
    copilot: CopilotEnv,
    role: str,
    expected: tuple[bool, bool, bool, bool],
) -> None:
    response = await client.get(STATUS, headers=await auth_headers(role))

    body = response.json()
    assert response.status_code == 200
    assert body["enabled"] is True
    assert (body["can_ask"], body["can_manage_documents"], body["can_run_agent"], body["can_approve_agent"]) == expected


async def test_a_supplier_portal_account_is_refused(
    client: AsyncClient, db_session: AsyncSession, roles: dict[str, Role], supplier: Supplier, copilot: CopilotEnv
) -> None:
    headers = await supplier_login(client, db_session, roles, supplier, "portal@example.com")

    assert (await client.get(STATUS, headers=headers)).status_code == 403


def test_starting_the_app_does_not_load_the_agent_or_document_libraries() -> None:
    code = (
        "import sys, app.main; "
        "libraries = ('langgraph', 'langchain_core', 'pypdf', 'langchain_text_splitters'); "
        "banned = [m for m in libraries if m in sys.modules]; "
        "print(','.join(banned))"
    )
    result = subprocess.run(  # noqa: S603 - fixed arguments, no input
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=120
    )

    assert result.stdout.strip() == ""
