"""评测执行的两个回归：多行问题载荷、失败回写时的时区相减。

两者都会让评测批次卡在第一题：前者使 run 秒失败（JOB_PAYLOAD_INVALID），
后者使失败结果写不回去，题目永远停在 running。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from xiaoying_quick.bootstrap.jobs import PermanentJobError, _required_payload_string
from xiaoying_quick.infrastructure.persistence.base import Base
from xiaoying_quick.infrastructure.persistence.models.eval_results import EvalResultModel
from xiaoying_quick.infrastructure.persistence.repositories.eval_results import (
    SqlAlchemyEvalResultRepository,
)

EVAL_QUESTION = (
    "【受控评测上下文：以下为模拟提问人身份/职位信息，不代表真实用户】\n"
    '{"姓名":"评测用户","职位":"销售分析师","区域":"全国"}\n\n'
    "问题：为什么 2026 年 YTD IMS 销售额同比增长了？主要来自哪里？"
)


def test_question_payload_accepts_newlines_and_tabs() -> None:
    payload = {"question": EVAL_QUESTION}
    assert _required_payload_string(
        payload, "question", max_length=10_000, multiline=True
    ) == EVAL_QUESTION.strip()
    assert _required_payload_string(
        {"question": "第一行\n第二行\t缩进"}, "question", max_length=10_000, multiline=True
    ) == "第一行\n第二行\t缩进"


def test_question_payload_still_rejects_other_control_characters() -> None:
    for bad in ("问题\x00", "问题\x1b[31m", "问题\r carriage"):
        with pytest.raises(PermanentJobError):
            _required_payload_string(
                {"question": bad}, "question", max_length=10_000, multiline=True
            )


def test_structural_payload_fields_stay_single_line() -> None:
    with pytest.raises(PermanentJobError):
        _required_payload_string({"session_id": "session_1\n注入"}, "session_id")
    assert _required_payload_string({"session_id": " session_1 "}, "session_id") == "session_1"


def test_finalize_execution_survives_naive_started_at_from_sqlite() -> None:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        repo = SqlAlchemyEvalResultRepository(session)
        batch = repo.create_batch(owner_user_id="usr_1", filename="surgery-eval-70.xlsx")
        # SQLite 取回的是裸时间，而调用方给的是带时区的 UTC 时间
        item = EvalResultModel(
            id="evali_1", batch_id=batch.id, sheet="why类", row_number=2,
            question="为什么同比增长？", status="running", attempt_count=1,
            claimed_by="evalworker_1", started_at=datetime(2026, 12, 14, 2, 49, 18),
        )
        session.add(item)
        session.flush()
        repo.finalize_execution(
            "evali_1", answer="", error="JOB_PAYLOAD_INVALID",
            finished_at=datetime(2026, 12, 14, 2, 49, 19, 500_000, tzinfo=timezone.utc),
        )
        assert item.duration == "1.500s"
        assert item.status == "failed"
        assert item.error == "JOB_PAYLOAD_INVALID"
        assert item.claimed_by == ""
    engine.dispose()


def test_finalize_execution_records_success_without_error() -> None:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        repo = SqlAlchemyEvalResultRepository(session)
        batch = repo.create_batch(owner_user_id="usr_1", filename="x.xlsx")
        item = EvalResultModel(
            id="evali_2", batch_id=batch.id, sheet="一星", row_number=2,
            question="销售额是多少？", status="running", attempt_count=1,
            started_at=datetime(2026, 12, 14, 2, 49, 18, tzinfo=timezone.utc),
        )
        session.add(item)
        session.flush()
        repo.finalize_execution(
            "evali_2", answer="16,653,374 元", error="",
            finished_at=datetime(2026, 12, 14, 2, 49, 48, tzinfo=timezone.utc),
        )
        assert item.duration == "30.000s"
        assert item.status == "done"
    engine.dispose()
