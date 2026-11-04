"""向量召回：集合按 `snapshot_id` 隔离，索引从**快照**构建，不读活表。

两条来自旧系统的教训：
1. 集合名必须带快照号。Chroma 按 id 覆盖写，两个快照共用一个集合会互相污染，
   而且是**静默**的（检索照样有结果，只是混了旧知识）。
2. 嵌入失败必须降级成"只用精确召回"，不能让整条链路挂掉 —— 但要留下 WARNING，
   否则会出现"向量召回一直没生效，谁也没发现"。

失败降级的判定写在 `enabled` 上，调用方据此在 trace 里记录"这轮有没有向量"。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

import httpx

from config.settings import settings
from lexicon.store import SnapshotBundle
from telemetry.logger import get_logger

log = get_logger(__name__)

COLLECTION_PREFIX = "lex_s"
# DashScope 兼容端点的单批上限是 10，超过直接 400（实测 16 报 InvalidParameter）
EMBED_BATCH = 10


@dataclass
class VectorHit:
    entity_id: int
    score: float
    text: str


class VectorIndex:
    def __init__(self, snapshot_id: int) -> None:
        self.snapshot_id = snapshot_id
        self.collection_name = f"{COLLECTION_PREFIX}{snapshot_id}"
        self.enabled = False
        self.reason = ""
        self._client: Any = None
        self._collection: Any = None

    # ------------------------------------------------------------------
    def ensure(self, bundle: SnapshotBundle) -> bool:
        """确保集合存在且条目数与快照一致。返回是否可用。"""
        try:
            import chromadb

            self._client = chromadb.PersistentClient(path=str(settings.vector_dir))
            self._collection = self._client.get_or_create_collection(
                name=self.collection_name,
                metadata={"snapshot_id": self.snapshot_id, "hnsw:space": "cosine"},
            )
        except Exception as exc:  # noqa: BLE001
            self.reason = f"chroma 不可用：{type(exc).__name__}"
            log.warning("向量索引初始化失败，降级为仅精确召回：{}", exc)
            return False

        docs = _documents(bundle)
        if not docs:
            self.reason = "快照无可索引条目"
            return False

        if self._collection.count() >= len(docs):
            self.enabled = True
            return True

        try:
            texts = [d["text"] for d in docs]
            vectors = embed(texts)
        except Exception as exc:  # noqa: BLE001
            self.reason = f"嵌入失败：{type(exc).__name__}"
            log.warning("嵌入失败，降级为仅精确召回：{}", exc)
            return False

        try:
            self._collection.upsert(
                ids=[d["id"] for d in docs],
                embeddings=vectors,
                documents=texts,
                metadatas=[d["metadata"] for d in docs],
            )
        except Exception as exc:  # noqa: BLE001
            self.reason = f"写入失败：{type(exc).__name__}"
            log.warning("向量写入失败，降级为仅精确召回：{}", exc)
            return False

        self.enabled = True
        log.info("向量索引就绪 collection={} 条目={}", self.collection_name, len(docs))
        return True

    # ------------------------------------------------------------------
    def query(self, text: str, k: int = 8) -> list[VectorHit]:
        if not self.enabled or self._collection is None:
            return []
        try:
            vec = embed([text])
            res = self._collection.query(
                query_embeddings=vec, n_results=k, include=["distances", "documents"]
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("向量检索失败（本轮忽略）：{}", exc)
            return []

        hits: list[VectorHit] = []
        ids = (res.get("ids") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        for rid, dist, doc in zip(ids, dists, docs, strict=False):
            eid = _entity_id(rid)
            if eid is None:
                continue
            hits.append(VectorHit(entity_id=eid, score=max(0.0, 1.0 - float(dist)), text=doc or ""))
        return hits


# ----------------------------------------------------------------------
def _entity_id(doc_id: str) -> int | None:
    try:
        return int(doc_id.split(":")[-1])
    except (ValueError, IndexError):
        return None


def _documents(bundle: SnapshotBundle) -> list[dict[str, Any]]:
    """索引文本 = 名称 + 业务名 + 别名 + 描述。**不索引样例值**（会频繁变化）。"""
    docs: list[dict[str, Any]] = []
    for bucket, etype in (("terms", "term"), ("values", "value"), ("metrics", "metric"),
                          ("relations", "relation")):
        for item in getattr(bundle, bucket, []) or []:
            aliases = " ".join(item.get("aliases") or [])
            meta = item.get("meta") or {}
            value_text = str(meta.get("value") or "")
            text = " ".join(
                p for p in (item.get("name"), item.get("business_name"), value_text,
                            aliases, item.get("biz_desc")) if p
            )
            docs.append(
                {
                    "id": f"{etype}:{item['id']}",
                    "text": text,
                    "metadata": {
                        "entity_type": etype,
                        "scope": "shared",
                        "domain_tag": item.get("domain_tag") or "",
                        "table": item.get("table") or "",
                        "column": item.get("column") or "",
                        "snapshot_id": bundle.snapshot_id,
                    },
                }
            )
    return docs


def embed(texts: list[str]) -> list[list[float]]:
    key = settings.llm_api_key.get_secret_value()
    if not key:
        raise RuntimeError("未配置 llm_api_key")
    model = settings.embedding_model
    if not model:
        raise RuntimeError("未配置 embedding_model")

    url = f"{settings.llm_base_url.rstrip('/')}/embeddings"
    out: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH):
        batch = texts[i : i + EMBED_BATCH]
        resp = httpx.post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "input": batch, "dimensions": settings.embedding_dimension},
            timeout=60.0,
        )
        resp.raise_for_status()
        data = resp.json()
        out.extend([d["embedding"] for d in sorted(data["data"], key=lambda x: x["index"])])
    return out


def collection_fingerprint(snapshot_id: int) -> str:
    """集合名 + 维度的指纹，写进 trace 用来说明"这轮用的哪个索引"。"""
    raw = f"{COLLECTION_PREFIX}{snapshot_id}:{settings.embedding_model}:{settings.embedding_dimension}"
    return hashlib.sha256(raw.encode()).hexdigest()[:12]
