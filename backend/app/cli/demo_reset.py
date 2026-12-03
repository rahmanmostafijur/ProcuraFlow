"""Restore the public demo: `python -m app.cli.demo_reset --confirm <database name>` (run it from a nightly cron).

Deletes all data except the roles and currencies, then builds the demo company again. Because it empties the
database it asks for two things: DEMO_MODE=true, and the name of the database being emptied, given as --confirm or,
at a terminal, typed when asked. A script that does not pass the right name is refused.
"""

import argparse
import asyncio
import logging
import sys
from collections.abc import Callable, Sequence

from app.core.config import Settings, get_settings
from app.db.session import AsyncSessionLocal, engine
from app.demo.accounts import DEMO_ACCOUNTS, demo_password
from app.demo.reset import DemoResetRefusedError, database_name, require_confirmation, reset_demo

logger = logging.getLogger(__name__)


async def run(settings: Settings) -> None:
    try:
        summary = await reset_demo(settings, AsyncSessionLocal)
    finally:
        await engine.dispose()
    logger.info(
        "Demo restored: %s users, %s suppliers, %s purchase orders, %s invoices, %s payments",
        summary.users,
        summary.suppliers,
        summary.purchase_orders,
        summary.invoices,
        summary.payments,
    )
    logger.info("Demo accounts (password for all: %s)", demo_password(settings))
    for account in DEMO_ACCOUNTS:
        logger.info("  %s  %s", account.email, account.description)


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app.cli.demo_reset", description="Restore the public demo.")
    parser.add_argument(
        "--confirm",
        metavar="DATABASE",
        help="the name of the database to empty; required when there is no terminal to ask at (cron)",
    )
    return parser.parse_args(argv)


def confirm_reset(
    settings: Settings, confirmation: str | None, *, interactive: bool, ask: Callable[[str], str]
) -> None:
    """Without --confirm, a person at a terminal is asked for the database name; a script is refused."""
    if confirmation is None and interactive:
        confirmation = ask(
            f"This deletes all data in the database '{database_name(settings)}'. Type its name to go on: "
        )
    require_confirmation(settings, confirmation)


def main(
    argv: Sequence[str] | None = None, *, interactive: bool | None = None, ask: Callable[[str], str] = input
) -> None:
    logging.basicConfig(level=logging.INFO)
    args = parse_args(argv)
    settings = get_settings()
    try:
        confirm_reset(
            settings,
            args.confirm,
            interactive=sys.stdin.isatty() if interactive is None else interactive,
            ask=ask,
        )
        asyncio.run(run(settings))
    except DemoResetRefusedError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
