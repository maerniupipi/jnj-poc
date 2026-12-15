"""向量存在控制库：条目很少（语义层几十条、知识文档几十段），检索在进程内逐条算余弦。"""

from __future__ import annotations

import hashlib
import math
from array import array
from collections.abc import Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from typing import Any, cast

import httpx
from sqlalchemy import delete, or_, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from xiaoying_quick.bootstrap.settings import Settings

from ..persistence.models.vector_index import VectorIndexModel
from .embedding import EmbeddingClient

_TIMEOUT = httpx.Timeout(20.0, connect=5.0)

#: 范围名：知识段落一个范围；语义层按版本各一个（semantic:v4），旧版本的可以整体清掉
KNOWLEDGE_SCOPE = "knowledge"
SEMANTIC_SCOPE = "semantic"
SEMANTIC_SCOPE_PREFIX = SEMANTIC_SCOPE + ":"


def semantic_scope(version: int) -> str:
    return f"{SEMANTIC_SCOPE_PREFIX}v{version}"


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def encode(vector: Sequence[float]) -> bytes:
    return array("f", vector).tobytes()


def decode(raw: bytes) -> array[float]:
    values: array[float] = array("f")
    values.frombytes(raw)
    return values


def cosine(left: array[float], right: array[float]) -> float:
    dot = norm_left = norm_right = 0.0
    for x, y in zip(left, right, strict=False):
        dot += x * y
        norm_left += x * x
        norm_right += y * y
    if norm_left <= 0.0 or norm_right <= 0.0:
        return 0.0
    return dot / math.sqrt(norm_left * norm_right)


class LocalVectorIndex:
    def __init__(
        self, session: Session, settings: Settings, *, client: httpx.Client | None = None
    ) -> None:
        self._session = session
        self._embedding = EmbeddingClient(settings)
        self._client = client

    @property
    def configured(self) -> bool:
        return self._embedding.configured

    def stored(self, scope: str, texts: Mapping[str, str]) -> dict[str, array[float]]:
        """已有且文字没变过的向量；只读。"""

        rows = self._session.scalars(
            select(VectorIndexModel).where(
                VectorIndexModel.model == self._embedding.identity,
                VectorIndexModel.scope == scope,
            )
        ).all()
        return {
            row.item_id: decode(row.embedding)
            for row in rows
            if row.item_id in texts and row.text_hash == text_hash(texts[row.item_id])
        }

    def ensure(
        self, scope: str, texts: Mapping[str, str], *, max_batches: int | None = None
    ) -> dict[str, array[float]]:
        """这些条目的向量；缺的或文字变了的就地补建，每批 10 条。

        ``max_batches`` 限制本次最多补几批：检索路径上只补一批，剩下的交给后台预热。
        """

        vectors = self.stored(scope, texts)
        # 控制库不是 WAL：读完先结束读事务，再去调向量模型，免得挡住别的线程提交
        self._session.commit()
        pending = [item_id for item_id in texts if item_id not in vectors]
        batches = list(self._embedding.batches(pending))
        limited = batches if max_batches is None else batches[:max_batches]
        if not limited:
            return vectors
        with self._http() as client:
            for batch in limited:
                embedded = self._embedding.embeddings([texts[item_id] for item_id in batch], client)
                for item_id, vector in zip(batch, embedded, strict=True):
                    self._save(scope, item_id, texts[item_id], vector)
                    vectors[item_id] = decode(encode(vector))
                self._session.commit()
        return vectors

    def search(
        self, scope: str, query: str, texts: Mapping[str, str], *, top: int
    ) -> dict[str, float]:
        """与 query 最相似的 top 个条目及其余弦相似度；一条向量都没有时返回空。"""

        vectors = self.stored(scope, texts)
        if not vectors:
            return {}
        with self._http() as client:
            vector = decode(encode(self._embedding.embeddings([query], client, query=True)[0]))
        ranked = sorted(
            ((cosine(vector, item), item_id) for item_id, item in vectors.items()),
            reverse=True,
        )
        return {item_id: score for score, item_id in ranked[:top]}

    def drop_others(self, scope_prefix: str, keep_scope: str) -> int:
        """同一类范围只留当前这一份：旧版本、旧向量模型留下的都不再需要。"""

        statement = delete(VectorIndexModel).where(
            VectorIndexModel.scope.like(scope_prefix + "%"),
            or_(
                VectorIndexModel.scope != keep_scope,
                VectorIndexModel.model != self._embedding.identity,
            ),
        )
        return self._remove(statement)

    def drop_missing(self, scope: str, keep: Iterable[str]) -> int:
        """范围里已经不在 ``keep`` 里的条目（文档改掉或下线的段落）。"""

        keep_ids = list(keep)
        if not keep_ids:
            return 0
        statement = delete(VectorIndexModel).where(
            VectorIndexModel.scope == scope,
            VectorIndexModel.item_id.not_in(keep_ids),
        )
        return self._remove(statement)

    def _remove(self, statement: Any) -> int:
        result = cast(CursorResult[Any], self._session.execute(statement))
        removed = int(result.rowcount or 0)
        self._session.commit()
        return removed

    def _save(self, scope: str, item_id: str, text: str, vector: Sequence[float]) -> None:
        row = self._session.get(VectorIndexModel, (self._embedding.identity, scope, item_id))
        digest = text_hash(text)
        if row is None:
            self._session.add(
                VectorIndexModel(
                    model=self._embedding.identity,
                    scope=scope,
                    item_id=item_id,
                    text_hash=digest,
                    embedding=encode(vector),
                )
            )
        else:
            row.text_hash = digest
            row.embedding = encode(vector)
        self._session.flush()

    def _http(self) -> AbstractContextManager[httpx.Client]:
        if self._client is not None:
            return nullcontext(self._client)
        return httpx.Client(timeout=_TIMEOUT, trust_env=False)
