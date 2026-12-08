"""Post-loop chart stage: judge model then ECharts payload (never an Agent tool)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from xiaoying_quick.application.charts import select_analysis_table
from xiaoying_quick.application.charts.heuristic import looks_like_metadata_question
from xiaoying_quick.infrastructure.llm.client import ChatCompletionClient

_LOGGER = logging.getLogger(__name__)


async def maybe_build_charts(
    *,
    client: ChatCompletionClient | None,
    question: str,
    answer: str,
    query_tables: list[dict[str, Any]],
    is_cancelled: Callable[[], bool] | None = None,
) -> dict[str, Any] | None:
    """Return chart.ready payload, or None to stay silent."""

    def cancelled() -> bool:
        return bool(is_cancelled and is_cancelled())

    if cancelled():
        return None
    table = select_analysis_table(query_tables)
    if table is None:
        _LOGGER.info("chart skip: no analysis table")
        return None
    if looks_like_metadata_question(question, answer):
        _LOGGER.info("chart skip: metadata-style question")
        return None
    if cancelled():
        return None
    from xiaoying_quick.application.charts.analysis import build_analysis_bundle
    from xiaoying_quick.shared.errors import ValidationFailed

    try:
        return build_analysis_bundle(table, question=question, title=question[:120])
    except ValidationFailed:
        return None
