"""Inspect the bound workbook without treating field profiles as business results."""

from __future__ import annotations

import json
import re

from xiaoying_quick.modules.agent import ToolCallResult, ToolSpec
from xiaoying_quick.shared.errors import ValidationFailed


def comparison_sources(question: str) -> set[str]:
    """Identify explicitly requested input sources in a workbook comparison."""
    if not re.search(r"对比|对照|比较|差[额异距值]|相差|[高低]多少|关联|合并|匹配|核对|对账|达成率|结合|compare|join|difference|reconcile", question, re.I):
        return set()
    book = r"(?:工作簿|工作表|上传的文件|附件|Excel|XLSX)"
    # Export formats and explicitly excluded inputs do not request workbook data.
    question = re.sub(r"(?:导出|保存|输出|下载|写入|转成|转为|无需|不使用|不要用|不用|忽略)"
                      r"\s*(?:为|到|成)?\s*(?:一个|新的)?\s*" + book, "", question, flags=re.I)
    if not re.search(book, question, re.I):
        return set()
    sources = {"xlsx"}
    lab = r"(?:实验室|业务库|业务数据库|DDI|laboratory|database)"
    question = re.sub(r"(?:不使用|不要用|不用|忽略|无需)(?:查询|使用)?\s*" + lab, "", question, flags=re.I)
    if re.search(lab, question, re.I):
        sources.add("gilead")
    return sources


def build_inspect_workbook_tool() -> ToolSpec:
    async def execute(context, arguments):
        try:
            profile = context.dependency("workbook_inspect")(
                str(arguments.get("table") or ""), arguments.get("columns")
            )
            return ToolCallResult(
                ok=True, output=json.dumps(profile, ensure_ascii=False), payload=profile,
            )
        except ValidationFailed as error:
            return ToolCallResult(ok=False, output=str(error))

    return ToolSpec(
        name="inspect_workbook",
        description=(
            "检查本轮已绑定Excel中一个sheet的相关字段，返回全部行的类型、空值、取值数量、"
            "数值范围、少量示例与可用的Excel格式提示。字段或单位含义不清时先检查，再决定是否澄清。"
            "每次最多10列，省略columns时检查前10列，可以分批检查。"
            "此结果仅用于理解文件，不能当作经营结果画图。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "table": {"type": "string", "description": "工作簿结构中的完整wb_表名"},
                "columns": {
                    "type": "array", "minItems": 1, "maxItems": 10,
                    "items": {"type": "string"}, "description": "当前问题需要核验的真实字段名",
                },
            },
            "required": ["table"], "additionalProperties": False,
        },
        executor=execute,
    )
