"""向量索引：语义层条目与知识段落的向量，按「向量模型 + 范围 + 条目」各存一行。"""

from __future__ import annotations

from sqlalchemy import LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base, TimestampMixin


class VectorIndexModel(TimestampMixin, Base):
    __tablename__ = "vector_index"

    # 向量模型标识：服务地址、模型名、维度一起算的哈希；换了模型就是另一套向量
    model: Mapped[str] = mapped_column(String(32), primary_key=True)
    # semantic:v4（语义层按版本）或 knowledge（知识段落）
    scope: Mapped[str] = mapped_column(String(64), primary_key=True)
    # metric:ims_act / dimension:bu，或知识段落的 content 哈希
    item_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    # 被向量化的那段文字的哈希：文字变了就重新向量化
    text_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # float32 小端字节串，维度由向量模型决定
    embedding: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
