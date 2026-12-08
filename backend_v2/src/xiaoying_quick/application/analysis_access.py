"""Bind historical results to the identity and data sources used to obtain them."""

import hashlib
import json
from typing import Any

from xiaoying_quick.shared.errors import Forbidden


def access_stamp(principal, bot, workbook_ids):
    sources = [
        principal.user_id,
        _auth_identity_fingerprint(principal),
        bot["id"],
        sorted(bot.get("lab_ids") or []),
        sorted(workbook_ids),
    ]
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
