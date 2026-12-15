"""向量模型服务的最小客户端：OpenAI 兼容的 embeddings 接口，密钥只在进程内使用。"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Iterator, Sequence

import httpx
from pydantic import SecretStr

from xiaoying_quick.bootstrap.settings import Settings

#: 服务端单次最多接受 10 条，超了直接拒绝（实测 batch size is invalid）
BATCH_SIZE = 10


class EmbeddingClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def configured(self) -> bool:
        return bool(getattr(self._settings, "knowledge_embedding_url", "") and self._secret())

    @property
    def identity(self) -> str:
        """同一套「服务地址 + 模型 + 维度」共用一份向量。"""

        settings = self._settings
        seed = (
            f"{settings.knowledge_embedding_url}|{settings.knowledge_embedding_model}"
            f"|{settings.knowledge_embedding_dimensions}"
        )
        return hashlib.sha256(seed.encode()).hexdigest()[:24]

    @property
    def dimensions(self) -> int:
        return int(self._settings.knowledge_embedding_dimensions)

    @staticmethod
    def batches(texts: Sequence[str]) -> Iterator[Sequence[str]]:
        for start in range(0, len(texts), BATCH_SIZE):
            yield texts[start : start + BATCH_SIZE]

    def embeddings(
        self, texts: Iterable[str], client: httpx.Client, *, query: bool = False
    ) -> list[list[float]]:
        settings = self._settings
        texts = list(texts)
        response = client.post(
            settings.knowledge_embedding_url,
            headers={"Authorization": "Bearer " + self._secret()},
            json={
                "model": settings.knowledge_embedding_model,
                "input": texts,
                "dimensions": settings.knowledge_embedding_dimensions,
            },
        )
        response.raise_for_status()
        payload = response.json()
        points = sorted(payload["data"], key=lambda point: point["index"])
        if [point["index"] for point in points] != list(range(len(texts))) or any(
            len(point["embedding"]) != settings.knowledge_embedding_dimensions for point in points
        ):
            raise ValueError("Unexpected knowledge embedding shape")
        if query and payload.get("usage"):
            from xiaoying_quick.modules.usage import record_llm_usage

            record_llm_usage(
                purpose="knowledge.search",
                model_id=settings.knowledge_embedding_model,
                usage=payload["usage"],
            )
        return [point["embedding"] for point in points]

    def _secret(self) -> str:
        key: object = getattr(self._settings, "knowledge_embedding_key", None)
        secret = key.get_secret_value() if isinstance(key, SecretStr) else key
        return str(secret or "")
