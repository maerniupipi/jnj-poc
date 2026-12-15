"""语义层与知识段落的向量索引：发布时、启动后在后台建，不放在提问链路上。"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from xiaoying_quick.bootstrap.settings import Settings
from xiaoying_quick.modules.knowledge.library import passages
from xiaoying_quick.modules.semantic.recall import index_items
from xiaoying_quick.modules.semantic.schema import SemanticLayer, parse_layer
from xiaoying_quick.modules.semantic.service import SemanticLayerService
from xiaoying_quick.shared.ids import new_id

from ..persistence.repositories.semantic import SqlAlchemySemanticLayerRepository
from .business_library import BusinessLibrary
from .embedding import EmbeddingClient
from .local_vectors import (
    KNOWLEDGE_SCOPE,
    SEMANTIC_SCOPE_PREFIX,
    LocalVectorIndex,
    semantic_scope,
)

_log = logging.getLogger(__name__)
SessionFactory = Callable[[], Session]


def index_semantic_layer(
    session: Session, settings: Settings, layer: SemanticLayer, version: int
) -> int:
    """一个已发布版本的指标与维度向量化：约 60 条分 6 批，一次二十秒左右。"""

    if not EmbeddingClient(settings).configured:
        return 0
    texts = index_items(layer)
    index = LocalVectorIndex(session, settings)
    vectors = index.ensure(semantic_scope(version), texts)
    if len(vectors) == len(texts):
        index.drop_others(SEMANTIC_SCOPE_PREFIX, semantic_scope(version))
    return len(vectors)


def index_semantic_revision(
    session_factory: SessionFactory, settings: Settings, version: int, content: Any
) -> int:
    layer, _errors = parse_layer(content)
    if layer is None:
        return 0
    with session_factory() as session:
        return index_semantic_layer(session, settings, layer, version)


def index_knowledge(session: Session, settings: Settings) -> int:
    """已发布的知识段落向量化，只建缺的；全部建齐后清掉已下线的段落。"""

    if not EmbeddingClient(settings).configured:
        return 0
    documents = BusinessLibrary(session, settings).documents()  # type: ignore[no-untyped-call]
    docs = [document for document in documents.values() if not document.reference]
    texts = {passage.key: passage.embedding_text for passage in passages(docs)}
    if not texts:
        return 0
    index = LocalVectorIndex(session, settings)
    vectors = index.ensure(KNOWLEDGE_SCOPE, texts)
    if len(vectors) == len(texts):
        index.drop_missing(KNOWLEDGE_SCOPE, texts)
    return len(vectors)


def warm_vectors(session_factory: SessionFactory, settings: Settings) -> None:
    """启动后在后台调用：已发布的语义层版本与全部知识段落。"""

    if not EmbeddingClient(settings).configured:
        return
    with session_factory() as session:
        published = SemanticLayerService(
            SqlAlchemySemanticLayerRepository(session), lambda: new_id("sem")
        ).published_layer()
        if published is not None:
            count = index_semantic_layer(session, settings, *published)
            _log.info("semantic vectors ready: v%s, %s items", published[1], count)
    with session_factory() as session:
        count = index_knowledge(session, settings)
        _log.info("knowledge vectors ready: %s passages", count)
