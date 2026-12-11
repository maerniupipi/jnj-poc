"""Bind historical results to the identity and data sources used to obtain them."""

import hashlib
import json
from collections.abc import Callable
from typing import Any

from xiaoying_quick.shared.errors import Forbidden


# 应用启动时注册：principal → 数据范围指纹。放在这里而不是改所有调用点的签名，
# 是因为 access_stamp 有近十处调用，范围解析需要数据库会话，只有应用层拿得到。
_scope_provider: Callable[[Any], str] | None = None


def register_scope_provider(provider: Callable[[Any], str] | None) -> None:
    global _scope_provider
    _scope_provider = provider


def access_stamp(principal, bot, workbook_ids):
    sources = [
        principal.user_id,
        _auth_identity_fingerprint(principal),
        bot["id"],
        sorted(bot.get("lab_ids") or []),
        sorted(workbook_ids),
    ]
    scope = _scope_provider(principal) if _scope_provider is not None else ""
    # 只有受限账号才纳入：不受限账号的指纹保持不变，已有的历史分析不会因升级而全部失效
    if scope and scope != "all":
        sources.append(f"data-scope:{scope}")
    return hashlib.sha256(json.dumps(sources, ensure_ascii=False).encode()).hexdigest()


def check_historical_scope(run, principal, bot, books):
    if run.owner_user_id != principal.user_id:
        raise Forbidden("只能使用本人的分析")
    meta = run.insight_meta or {}
    current = access_stamp(principal, bot, books)
    recorded = meta.get("analysis_access")
    if recorded:
        if recorded != current:
            raise Forbidden("数据权限或来源已有变化，请按当前范围重新分析")
    return current


def _auth_identity_fingerprint(principal: Any) -> str:
    payload = {
        "auth_type": principal.auth_type.value,
        "auth_info": principal.auth_info,
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
