"""Copilot housekeeping from cron: `python -m app.cli.copilot_maintenance [--prune] [--requeue]` (both by default).

Run it daily for the pruning. The requeue step is cheap, so it may also be run every few minutes to index stalled
documents again without anyone pressing Retry. It does nothing, and builds no provider, while the Copilot is off.
"""

import argparse
import asyncio
import logging

from app.core.config import get_settings
from app.db.session import AsyncSessionLocal, engine

logger = logging.getLogger(__name__)


async def run(*, prune: bool, requeue: bool) -> dict[str, int]:
    settings = get_settings()
    if not settings.copilot_enabled:
        logger.info("The Copilot is off; nothing to do")
        return {"checkpoint_runs_pruned": 0, "documents_requeued": 0}
    # Imported here so a deployment with the Copilot off never loads LangGraph or the providers.
    from app.copilot.checkpointer import close_checkpointing, open_checkpointing  # noqa: PLC0415
    from app.copilot.providers import build_providers  # noqa: PLC0415
    from app.services import copilot_maintenance_service as maintenance  # noqa: PLC0415
    from app.storage import get_storage  # noqa: PLC0415

    pruned = requeued = 0
    if prune:
        checkpointing = await open_checkpointing(settings.database_url)
        try:
            async with AsyncSessionLocal() as db:
                pruned = await maintenance.prune_checkpoints(
                    db, checkpointing.saver, retention_days=settings.copilot_checkpoint_retention_days
                )
        finally:
            await close_checkpointing(checkpointing)
    if requeue:
        requeued = await maintenance.requeue_stale_documents(
            AsyncSessionLocal, get_storage(), build_providers(settings), settings
        )
    await engine.dispose()
    return {"checkpoint_runs_pruned": pruned, "documents_requeued": requeued}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prune", action="store_true", help="remove old checkpoints of finished agent runs")
    parser.add_argument("--requeue", action="store_true", help="index stalled documents again")
    arguments = parser.parse_args()
    both = not (arguments.prune or arguments.requeue)
    logging.basicConfig(level=logging.INFO)
    result = asyncio.run(run(prune=arguments.prune or both, requeue=arguments.requeue or both))
    logger.info("Copilot maintenance finished: %s", result)


if __name__ == "__main__":
    main()
