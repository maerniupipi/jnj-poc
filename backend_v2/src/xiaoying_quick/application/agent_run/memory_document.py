"""The asker's memory document: sections, prompt block and statement capture.

Personal memory rows are stored one fact per row, so each keeps its own
version history, but they are read as one document: a section per heading
and a bullet per fact. That document is what the model sees before every
answer and what the「我的记忆」panel shows, so both sides agree on what
the user has told the assistant.

Statement capture is the deterministic half of「说「记住…」也会自动写进来」:
the prompt asks the model to call ``memory_save``, and the loop uses
:func:`capture_statement` afterwards to write the statement itself when the
model only acknowledged it.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence

#: The whole document is primed into every turn; a memory larger than this is
#: cut after the earlier sections rather than silently dropping the tail.
MEMORY_PROMPT_MAX_CHARS = 6_000
MEMORY_ITEM_MAX_CHARS = 300
_UNKNOWN_SECTION = "其他"

#: Document sections in display order.
SECTION_ORDER: tuple[str, ...] = ("称呼", "关于我", "偏好", "口径约定", "在做的事")
#: Section a stored category renders under. Older keys keep their rows but
#: share a section with the key the memory tool writes today.
CATEGORY_SECTIONS: dict[str, str] = {
    "address": "称呼",
    "about": "关于我",
    "preference": "偏好",
    "convention": "口径约定",
    "scope": "口径约定",
    "metric_definition": "口径约定",
    "terminology": "口径约定",
    "ongoing": "在做的事",
    "recent": "在做的事",
}
#: Category keys the memory tool may write, in document order.
MEMORY_TOOL_CATEGORIES: tuple[str, ...] = (
    "address",
    "about",
    "preference",
    "convention",
    "ongoing",
)

_PROMPT_HEADER = "## 个人记忆（当前用户的长期偏好与口径；每次回答前都会读取，回答时必须遵守）"

_ADDRESS = re.compile(
    r"^(?:请|麻烦|以后|今后|之后|往后|那你|你|都)?(?:叫我|称呼我|称呼我为|称呼我是|管我叫|喊我|叫我一声)"
    r"(?:为|作|是)?\s*(?P<name>.{1,40}?)\s*(?:吧|就好|就行了|即可|啦)?$"
)
_NAME = re.compile(r"^(?:我|本人)(?:姓|名叫|叫)(?P<name>[\u4e00-\u9fffA-Za-z·]{1,20})$")
_ABOUT = re.compile(
    r"^(?:我|本人)(?:是|负责|分管|主管|主要做|岗位是|职位是|职务是|所在|隶属于|在.{1,30}?(?:工作|任职)).{0,120}$"
)
_ONGOING = re.compile(
    r"^(?:(?:我|本人)?(?:最近|目前|现在|近期|这段时间|这阵子)(?:正在?|在|忙着|忙)?"
    r"|(?:我|本人)(?:正在|在|忙着|忙)|正在|忙着)(?P<body>.{2,80})$"
)
_REMEMBER = re.compile(
    r"^(?:请|麻烦|那你|你)?(?:帮我|给我)?(?:记住|记得|记一下|记录一下|记着)\s*[:：,，]?\s*(?P<body>.+)$"
)
_FROM_NOW = re.compile(
    r"^(?:以后|之后|今后|往后|从今以后|从现在起|接下来|日后)"
    r"(?:起|开始)?(?:都|请|一律|默认|每次|再|要|给我|帮|把|用|按|只|优先|自动|记得|记住)?\s*(?P<body>.+)$"
)
_DEFAULT = re.compile(r"^(?:默认|一律|统一)(?P<body>.{2,200})$")
#: A request for this turn («记得帮我查一下…») is not something to remember.
_ONE_OFF = re.compile(
    r"^(?:帮我|给我|替我|麻烦)?(?:查|看|算|列|找|显示|告诉|搜|出|做|生成|画"
    r"|把.{0,10}?(?:查|列|显示))"
)
#: How numbers are shown is a preference even when it says how to convert.
_DISPLAY_PREFERENCE = re.compile(r"金额|单位|万元|千元|用元|用万|换算")
_CONVENTION = re.compile(
    r"口径|定义|视为|算作|当作|计算|取数|过滤|包含|不含|剔除|汇总|字段|表|维度|指标|原则|订单|库存|分配"
    r"|YTD|QTD|MTD|同比|环比|当月|当季|当年|按.{1,30}?(?:算|取|计)"
)


def section_label(category: object) -> str:
    return CATEGORY_SECTIONS.get(str(category or "").strip(), _UNKNOWN_SECTION)


def _section_rank(label: str) -> int:
    try:
        return SECTION_ORDER.index(label)
    except ValueError:
        return len(SECTION_ORDER)


def sort_memory(entries: Iterable) -> list:
    """Oldest fact first inside each section, sections in document order."""

    return sorted(
        entries,
        key=lambda entry: (
            _section_rank(section_label(entry.category)),
            str(entry.created_at),
        ),
    )


def _item_text(content: object, limit: int = MEMORY_ITEM_MAX_CHARS) -> str:
    text = " ".join(str(content or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def compose_document(entries: Iterable) -> str:
    """Markdown of the whole document: ``##`` per section, ``-`` per fact."""

    lines: list[str] = []
    heading = None
    for entry in sort_memory(entries):
        label = section_label(entry.category)
        if label != heading:
            if lines:
                lines.append("")
            lines.append(f"## {label}")
            heading = label
        lines.append(f"- {_item_text(entry.content)}")
    return "\n".join(lines) + "\n" if lines else ""


def memory_prompt_block(
    entries: Sequence, *, max_chars: int = MEMORY_PROMPT_MAX_CHARS
) -> str:
    """The document as a system-prompt block, earlier sections first.

    称呼 and 关于我 come before 偏好 and 口径约定 on purpose: when a long
    memory hits the cap, what is cut is the tail of 在做的事, never the way
    the user asked to be addressed.
    """

    ordered = sort_memory(entries)
    if not ordered:
        return ""
    chunks: list[str] = []
    heading = None
    used = len(_PROMPT_HEADER)
    for entry in ordered:
        label = section_label(entry.category)
        chunk = ("\n### " + label if label != heading else "") + "\n- " + _item_text(entry.content)
        if used + len(chunk) > max_chars:
            break
        chunks.append(chunk)
        used += len(chunk)
        heading = label
    text = _PROMPT_HEADER + "".join(chunks)
    omitted = len(ordered) - len(chunks)
    if omitted:
        text += f"\n（记忆较长，另有 {omitted} 条未展示）"
    return "\n\n" + text


def normalize_memory_text(text: object) -> str:
    """The form the content guard stores, for comparing a statement with saved rows."""

    return unicodedata.normalize("NFKC", " ".join(str(text or "").split()))


def same_statement(left: object, right: object) -> bool:
    return normalize_memory_text(left) == normalize_memory_text(right)


def _normalize(text: object) -> str:
    """Collapse whitespace only: the user's own punctuation is kept verbatim."""

    return " ".join(str(text or "").split()).rstrip("。.!！~～ ")


def _is_question(text: str) -> bool:
    if re.search(r"[吗呢?？]$", text):
        return True
    return bool(re.search(r"(是什么|有哪些|有没有|哪一些|多少)$", text))


def _classify(body: str) -> str:
    if _DISPLAY_PREFERENCE.search(body):
        return "preference"
    if _CONVENTION.search(body):
        return "convention"
    return "preference"


def capture_statement(text: object, *, depth: int = 0) -> tuple[str, str] | None:
    """Turn an explicit memory statement into ``(category, content)``.

    Recognizes how the user asks to be addressed, who they are, what they are
    working on, and 记住/以后都/默认 statements. Questions and anything that
    merely mentions remembering are left alone: the model handles those.
    """

    flat = _normalize(text)
    # Match on an NFKC copy so「记住：」and「记住:」read the same, while the
    # stored sentence stays exactly as the user typed it.
    probe = unicodedata.normalize("NFKC", flat)
    if len(flat) < 3 or _is_question(probe):
        return None

    match = _ADDRESS.match(probe)
    if match and match.group("name"):
        return "address", f"称呼：{match.group('name')}"
    match = _NAME.match(probe)
    if match:
        return "address", f"称呼：{match.group('name')}"

    if _ABOUT.match(probe):
        return "about", flat
    match = _ONGOING.match(probe)
    if match and match.group("body"):
        return "ongoing", flat

    for pattern in (_REMEMBER, _FROM_NOW, _DEFAULT):
        match = pattern.match(probe)
        if not match:
            continue
        start, end = match.start("body"), match.end("body")
        body = probe[start:end].strip(" ,:")
        shown = flat[start:end].strip("，, ：:")
        if len(body) < 2 or _ONE_OFF.match(body):
            return None
        if depth < 1:
            nested = capture_statement(shown, depth=depth + 1)
            if nested is not None:
                return nested
        return _classify(body), shown
    return None


__all__ = [
    "CATEGORY_SECTIONS",
    "MEMORY_PROMPT_MAX_CHARS",
    "MEMORY_TOOL_CATEGORIES",
    "SECTION_ORDER",
    "capture_statement",
    "compose_document",
    "memory_prompt_block",
    "normalize_memory_text",
    "same_statement",
    "section_label",
    "sort_memory",
]
