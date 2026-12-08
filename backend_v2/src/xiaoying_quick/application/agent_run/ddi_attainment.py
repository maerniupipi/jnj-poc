"""Run an unambiguous nationwide monthly KPI through the usual DDI tools."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
import re
import unicodedata

from xiaoying_quick.infrastructure.llm import ToolCallFragment
from xiaoying_quick.infrastructure.llm.client import AssistantTurn
from xiaoying_quick.shared.ids import new_id


@dataclass(frozen=True)
class NationalAmountAttainment:
    month: int
    currency: str

    def turn(self, question, run_id, artifacts, query_tables, scope):
        if query_tables:
            return AssistantTurn(self.answer(query_tables[-1], scope), "", (), "stop")
        if artifacts.tool_records(run_id, "query_db"):
            return AssistantTurn("本次数据库查询未能取得金额达成率，请稍后重试。", "", (), "stop")
        sql_calls = artifacts.tool_records(run_id, "generate_sql")
        if sql_calls:
            result = sql_calls[-1]
            ref = result["payload"].get("sql_ref")
            if not result["ok"] or not ref:
                return AssistantTurn("SQL 实验室未能生成这项指标的查询，请查看工具结果。", "", (), "stop")
            name, arguments = "query_db", {"sql": ref}
        else:
            name, arguments = "generate_sql", {"lab_id": "actual", "question": question}
        call = ToolCallFragment(new_id("call"), name, json.dumps(arguments, ensure_ascii=False))
        return AssistantTurn("", "", (call,), "tool_calls")

    def answer(self, table, scope):
        rows = table["rows"]
        if table["truncated"] or table["columns"] != [f"金额进度{self.currency}"] or len(rows) != 1 or len(rows[0]) != 1:
            return "SQL 实验室未返回全国整体的单行结果，无法确认金额达成率。"
        year, month = divmod(self.month, 100)
        coverage = "全国" if scope == "all" else "当前授权范围内"
        unit = "美元" if self.currency == "USD" else "人民币"
        label = f"{year} 年 {month} 月{coverage}金额达成率（{unit}）"
        if rows[0][0] is None:
            return f"{year} 年 {month} 月{coverage}没有可计算的金额达成率，实际金额或预估金额缺失，或预估金额为零。"
        try:
            rate = Decimal(str(rows[0][0]))
        except InvalidOperation:
            rate = Decimal("NaN")
        if not rate.is_finite():
            return f"{label}的查询结果无效。"
        return f"**{label}为 {rate:.2%}。**\n\n按当月实际销售金额合计除以预估金额合计计算。"


def national_amount_attainment(question):
    text = "".join(unicodedata.normalize("NFKC", question).split()).rstrip("?。")
    match = re.fullmatch(
        r"(?:请问)?((?:19|20)[0-9]{2})年(0?[1-9]|1[0-2])月全国(?:整体|总体|总计)?"
        r"(人民币|美元|CNY|USD)?金额(?:达成率|进度)(?:是?多少|为多少)?",
        text, re.IGNORECASE,
    )
    if match is None:
        return None
    year, month, currency = match.groups()
    unit = "USD" if (currency or "").upper() in ("USD", "美元") else "CNY"
    return NationalAmountAttainment(int(year) * 100 + int(month), unit)
