"""问答链路里的语义层目录：全部指标的「id｜名称」常驻，详情只给本次问题召回到的。"""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence

import httpx
from sqlalchemy.orm import Session

from xiaoying_quick.bootstrap.settings import Settings
from xiaoying_quick.infrastructure.monthly_quota import QuotaUnavailable, capacity
from xiaoying_quick.infrastructure.search.embedding import EmbeddingClient
from xiaoying_quick.infrastructure.search.local_vectors import LocalVectorIndex, semantic_scope
from xiaoying_quick.infrastructure.search.semantic_index import (
    SessionFactory,
    index_semantic_layer,
)
from xiaoying_quick.modules.semantic import SemanticLayer, prompt_catalog
from xiaoying_quick.modules.semantic.recall import (
    Recall,
    expand_metrics,
    index_items,
    is_analysis_question,
    lexical_recall,
    merge,
    question_body,
    recall_catalog,
    vector_seeds,
)

_logger = logging.getLogger(__name__)
_lock = threading.Lock()
#: 已在后台建索引的「向量模型 + 版本」，避免每次提问都再起一个线程
_scheduled: set[tuple[str, int]] = set()


def catalog_for_question(
    database: Session,
    session_factory: SessionFactory,
    settings: Settings,
    published: tuple[SemanticLayer, int],
    *,
    question: str,
    earlier_questions: Sequence[str] = (),
) -> str:
    layer, version = published
    if any(is_analysis_question(item) for item in (question, *earlier_questions)):
        # 开放分析题（为什么、表现如何、主要来自哪里）要通看全部口径才好选指标：给全量目录
        return prompt_catalog(layer, version=version)
    recall = lexical_recall(layer, question, earlier_questions)
    if not recall.metrics:
        # 文本一个指标都没命中才花一次向量调用（实测约两秒）；命中了就不让用户多等
        query = question_body(question) or "\n".join(
            question_body(item) for item in earlier_questions
        )
        found = _vector_seeds(database, session_factory, settings, published, query)
        recall = merge(
            recall,
            Recall(expand_metrics(layer, found.metrics, question), found.dimensions),
        )
    if not recall:
        # 一个都没召回：宁可长，也不能让模型看不见口径
        return prompt_catalog(layer, version=version)
    return recall_catalog(layer, version=version, recall=recall)


def _vector_seeds(
    database: Session,
    session_factory: SessionFactory,
    settings: Settings,
    published: tuple[SemanticLayer, int],
    query: str,
) -> Recall:
    layer, version = published
    empty = Recall()
    if not query.strip() or not EmbeddingClient(settings).configured:
        return empty
    texts = index_items(layer)
    index = LocalVectorIndex(database, settings)
    scope = semantic_scope(version)
    vectors = index.stored(scope, texts)
    if len(vectors) < len(texts):
        # 还没建齐：后台补建，本次不等待
        _schedule_indexing(session_factory, settings, published)
    if not vectors:
        return empty
    try:
        with capacity(len(query.encode("utf-8")) + 8):
            scores = index.search(scope, query, texts, top=len(texts))
    except QuotaUnavailable:
        return empty
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as error:
        _logger.warning("semantic vector recall unavailable (%s)", type(error).__name__)
        return empty
    return vector_seeds(layer, scores)


def _schedule_indexing(
    session_factory: SessionFactory, settings: Settings, published: tuple[SemanticLayer, int]
) -> None:
    layer, version = published
    key = (EmbeddingClient(settings).identity, version)
    with _lock:
        if key in _scheduled:
            return
        _scheduled.add(key)

    def run() -> None:
        try:
            with session_factory() as session:
                index_semantic_layer(session, settings, layer, version)
        except Exception:  # noqa: BLE001 - 建索引失败只影响召回质量，下一次提问会再试
            _logger.warning("semantic vector indexing deferred", exc_info=True)
        finally:
            with _lock:
                _scheduled.discard(key)

    threading.Thread(target=run, name="semantic-vector-index", daemon=True).start()
