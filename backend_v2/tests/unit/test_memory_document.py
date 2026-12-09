"""The memory document: sections, the primed prompt block, and statement capture."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import pytest

from xiaoying_quick.application.agent_run.memory_document import (
    MEMORY_PROMPT_MAX_CHARS,
    capture_statement,
    compose_document,
    memory_prompt_block,
    section_label,
)


@dataclass(frozen=True)
class _Entry:
    category: str
    content: str
    created_at: datetime


_T0 = datetime(2026, 1, 1)


def _at(minutes: int) -> datetime:
    return _T0 + timedelta(minutes=minutes)


def test_older_category_keys_render_under_their_section() -> None:
    assert section_label("scope") == "口径约定"
    assert section_label("metric_definition") == "口径约定"
    assert section_label("recent") == "在做的事"
    assert section_label("address") == "称呼"
    assert section_label("something-else") == "其他"


def test_document_lists_sections_in_order_and_facts_oldest_first() -> None:
    document = compose_document(
        [
            _Entry("recent", "近期提问偏好：指标侧重同比", _at(5)),
            _Entry("preference", "以后回答先给结论", _at(2)),
            _Entry("address", "称呼：罗氏小伙伴", _at(9)),
            _Entry("scope", "用户结论：金额口径", _at(1)),
            _Entry("preference", "金额一律用元", _at(3)),
        ]
    )
    assert document == (
        "## 称呼\n"
        "- 称呼：罗氏小伙伴\n"
        "\n"
        "## 偏好\n"
        "- 以后回答先给结论\n"
        "- 金额一律用元\n"
        "\n"
        "## 口径约定\n"
        "- 用户结论：金额口径\n"
        "\n"
        "## 在做的事\n"
        "- 近期提问偏好：指标侧重同比\n"
    )


def test_empty_memory_primes_nothing() -> None:
    assert memory_prompt_block([]) == ""


def test_prompt_block_holds_the_whole_document() -> None:
    block = memory_prompt_block(
        [_Entry("address", "称呼：罗总", _T0), _Entry("convention", "库存分配按 FEFO 原则", _at(1))]
    )
    assert block.startswith("\n\n## 个人记忆")
    assert "### 称呼\n- 称呼：罗总" in block
    assert "### 口径约定\n- 库存分配按 FEFO 原则" in block
    assert "未展示" not in block


def test_long_memory_keeps_earlier_sections_and_says_what_was_cut() -> None:
    long_fact = "最近在核对第 {index} 项库存与效期要求的匹配情况" * 6
    entries = [
        _Entry("address", "称呼：罗总", _at(0)),
        *(
            _Entry("ongoing", long_fact.format(index=index), _at(index + 1))
            for index in range(1, 60)
        ),
    ]
    block = memory_prompt_block(entries, max_chars=2_000)
    assert "### 称呼\n- 称呼：罗总" in block
    assert len(block) <= 2_000 + 60
    assert "未展示）" in block
    # The default cap is generous enough for a realistic document.
    assert MEMORY_PROMPT_MAX_CHARS >= 6_000


_WORKING = "我最近在核对瑞明效期要求与可用库存，评估能否满足供应"
_MONEY = "以后金额一律用元（原表千元按 ×1000 换算）"
_DEMAND = "以后需求数量按现有未交订单（Open SO）行物料算"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("叫我罗氏小伙伴", ("address", "称呼：罗氏小伙伴")),
        ("以后叫我罗总", ("address", "称呼：罗总")),
        ("请称呼我为罗工", ("address", "称呼：罗工")),
        ("我叫张三", ("address", "称呼：张三")),
        ("我姓罗", ("address", "称呼：罗")),
        ("我负责华东区和 CL，周报给 Lucy 看", ("about", "我负责华东区和 CL，周报给 Lucy 看")),
        ("记住我负责华东区", ("about", "我负责华东区")),
        ("我在强生医疗工作", ("about", "我在强生医疗工作")),
        (_WORKING, ("ongoing", _WORKING)),
        ("我正在做季度复盘", ("ongoing", "我正在做季度复盘")),
        (_MONEY, ("preference", _MONEY.removeprefix("以后"))),
        ("以后回答先给结论。", ("preference", "回答先给结论")),
        ("记住库存分配按 FEFO 原则", ("convention", "库存分配按 FEFO 原则")),
        (_DEMAND, ("convention", _DEMAND.removeprefix("以后"))),
        ("默认按当年 YTD", ("convention", "按当年 YTD")),
    ],
)
def test_explicit_statements_become_memory(text: str, expected: tuple[str, str]) -> None:
    assert capture_statement(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "2026年9月全国销售金额是多少",
        "按月汇总销售金额，并找出销售额最高的三个月",
        "你记得我上次问什么吗",
        "以后呢",
        "在吗",
        "在看一下华东的销售",
        "记得帮我查一下华东的销售",
        "记住我的密码是多少",
        "记住",
        "以后都",
    ],
)
def test_questions_and_one_off_requests_are_not_memory(text: str) -> None:
    assert capture_statement(text) is None
