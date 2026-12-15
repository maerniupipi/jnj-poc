"""系统默认看板「IMS 业绩概览」：实时查已发布的语义层，按查看人的数据范围过滤。

和问答走同一套编译与范围注入，所以看板上的数和问出来的一致；受限账号只看到自己范围内的数。
各区块分开查，某一块失败只在该块报错，不拖垮整个看板。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Protocol

from xiaoying_quick.application.data_scope import scope_summary
from xiaoying_quick.modules.semantic import (
    ScopeDenied,
    SemanticCompileError,
    SemanticLayer,
    SemanticQueryError,
    SemanticScope,
    TimeSpecError,
    compile_query,
    resolve_query,
)

WINDOWS = ("ytd", "qtd", "month")
KPI_METRICS = ("ims_act", "ims_act_ly", "ims_yoy", "ims_bp", "ims_achi", "ims_gap")
# 全年预算进度只对年度累计有意义：季度 / 当月的实际除以全年计划没有可比性。
# 「全年计划」本身在语义层里是隐藏指标查不了，由 实际 ÷ 全年达成率 反推
ANNUAL_METRICS = ("ims_annual_achi",)
TOP_HOSPITALS = 10
_MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
_MAX_ROWS = 500


class Executor(Protocol):
    dialect: str

    def execute(self, sql: str, max_rows: int) -> tuple[Any, Any, bool, int]: ...


def build_ims_overview(
    layer: SemanticLayer,
    executor: Executor,
    scope: SemanticScope | None,
    *,
    window: str = "ytd",
    anchor: str | None = None,
) -> dict[str, Any]:
    if window not in WINDOWS:
        raise ValueError(f"window 只能是 {' / '.join(WINDOWS)}")
    boundary = layer.data_boundaries.get("ims_actual") or layer.default_anchor
    if anchor is not None and not _MONTH.match(anchor):
        raise ValueError("anchor 须为 YYYY-MM")
    anchor = anchor or boundary
    if anchor is None:
        raise ValueError("语义层没有 IMS 的数据边界，无法确定月份")
    if boundary and anchor > boundary:
        raise ValueError(f"所选月份晚于最新数据（{boundary}）")

    year, month = int(anchor[:4]), int(anchor[5:])
    time = {"window": window, "anchor": anchor}
    board: dict[str, Any] = {
        "window": window,
        "anchor": anchor,
        "boundary": boundary,
        "months": _recent_months(boundary or anchor, 12),
        "time_progress": {"ytd": month / 12, "qtd": ((month - 1) % 3 + 1) / 3}.get(window),
        "scope": scope_summary(scope, layer),
        "denied": False,
        "message": "",
        "kpis": {},
        "trend": [],
        "bu": [],
        "hospitals": [],
        "errors": {},
    }

    def run(section: str, payload: Mapping[str, Any]) -> list[dict[str, Any]] | None:
        try:
            compiled = compile_query(layer, resolve_query(layer, payload), dialect=executor.dialect, scope=scope)
            columns, rows, _truncated, _ms = executor.execute(compiled.sql, _MAX_ROWS)
        except ScopeDenied:
            raise
        except (SemanticQueryError, SemanticCompileError, TimeSpecError) as exc:
            board["errors"][section] = getattr(exc, "message", None) or str(exc)
            return None
        except Exception as exc:  # noqa: BLE001 — 数据源报错只影响这一块
            board["errors"][section] = f"数据源执行失败：{str(exc)[:200]}"
            return None
        return [{str(c): _number(v) for c, v in zip(columns, row)} for row in rows]

    try:
        kpi_metrics = KPI_METRICS + (ANNUAL_METRICS if window == "ytd" else ())
        rows = run("kpis", {"metrics": list(kpi_metrics), "time": time})
        if rows:
            kpis = rows[0]
            act, annual = kpis.get("ims_act"), kpis.get("ims_annual_achi")
            if window == "ytd":
                kpis["ims_bp_full_year"] = act / annual if act is not None and annual else None
            board["kpis"] = kpis

        rows = run("trend", {
            "metrics": ["ims_act", "ims_bp", "ims_achi"],
            "dimensions": ["month"],
            "time": {"start": f"{year}-01", "end": anchor},
            "order_by": [{"field": "month"}],
        })
        board["trend"] = rows or []

        rows = run("bu", {
            "metrics": ["ims_act", "ims_achi", "ims_yoy"],
            "dimensions": ["bu"],
            "time": time,
            "order_by": [{"field": "ims_act", "desc": True}],
        })
        if rows:
            total = sum(r.get("ims_act") or 0 for r in rows)
            for row in rows:
                row["share"] = (row.get("ims_act") or 0) / total if total else None
        board["bu"] = rows or []

        rows = run("hospitals", {
            "metrics": ["ims_act", "ims_yoy"],
            "dimensions": ["hospital"],
            "time": time,
            # 金额相同时按编码排，刷新前后顺序不跳
            "order_by": [{"field": "ims_act", "desc": True}, {"field": "hospital"}],
            "limit": TOP_HOSPITALS,
        })
        if rows:
            names = _hospital_names(layer, executor, [str(r["hospital"]) for r in rows])
            board["hospitals"] = [
                {"hospital": str(r["hospital"]), "name": names.get(str(r["hospital"]), str(r["hospital"])),
                 "ims_act": r.get("ims_act"), "ims_yoy": r.get("ims_yoy")}
                for r in rows
            ]
    except ScopeDenied as exc:
        # IMS 全部绑定了组织，只有「完全没有授权」才会走到这里
        return {**board, "denied": True, "message": exc.message, "kpis": {}, "trend": [], "bu": [],
                "hospitals": [], "errors": {}}
    return board


def _hospital_names(layer: SemanticLayer, executor: Executor, codes: list[str]) -> dict[str, str]:
    """医院名称从 IMS 模型关联的医院维表取。维表是参照数据、不含业绩，编码已经过范围过滤；
    取不到（没有维表、没勾选白名单）就显示编码。"""

    model = layer.model("ims_actual")
    join = next((j for j in (model.joins if model else ()) if j.id == "hospital"), None)
    if join is None or not codes or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", join.table):
        return {}
    literals = ", ".join("'" + code.replace("'", "''") + "'" for code in codes)
    try:
        _cols, rows, _t, _ms = executor.execute(
            f"SELECT customer_code, customer_name FROM {join.table} WHERE customer_code IN ({literals})", len(codes)
        )
    except Exception:  # noqa: BLE001
        return {}
    return {str(code): str(name) for code, name in rows if name}


def _recent_months(last: str, count: int) -> list[str]:
    year, month = int(last[:4]), int(last[5:])
    months = []
    for _ in range(count):
        months.append(f"{year}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return months


def _number(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    return value
