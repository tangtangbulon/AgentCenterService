import hashlib
import os
from typing import Any

from langchain_core.documents import Document

from base import config, logger
from base.model_registry import detect_device, model_registry

rag_qa_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def validate_source_filter(source_filter: str | None) -> str:
    """Whitelist source_filter against config.VALID_SOURCES to prevent Milvus expression injection."""
    if source_filter is None or source_filter == "" or source_filter == "all":
        return ""
    if not isinstance(source_filter, str) or source_filter not in config.VALID_SOURCES:
        raise ValueError(f"Invalid source_filter: {source_filter!r}")
    return f"source == '{source_filter}'"


def rank_docs_by_scores(scores, docs: list[Document]) -> list[Document]:
    """Sort documents strictly by score descending (never comparing Document objects on ties)."""
    ranked = sorted(enumerate(scores), key=lambda x: float(x[1]), reverse=True)
    return [docs[idx] for idx, _ in ranked]


class VectorStore:
    def __init__(
        self,
        collection_name=config.MILVUS_COLLECTION_NAME,
        host=config.MILVUS_HOST,
        port=config.MILVUS_PORT,
        database=config.MILVUS_DATABASE_NAME,
        client: Any = None,
        embedding_function: Any = None,
        reranker: Any = None,
    ):
        self.collection_name = collection_name
        self.host = host
        self.port = port
        self.database = database
        self.logger = logger
        self.device = detect_device(config.DEVICE)

        if reranker is not None:
            self.reranker = reranker
        else:
            from sentence_transformers import CrossEncoder
            reranker_path = os.path.join(rag_qa_path, "models", "bge-reranker-large")
            self.reranker = model_registry.get_or_load(
                f"reranker:{reranker_path}:{self.device}",
                lambda: CrossEncoder(reranker_path, device=self.device),
            )

        if embedding_function is not None:
            self.embedding_function = embedding_function
        else:
            from milvus_model.hybrid import BGEM3EmbeddingFunction
            m3_path = os.path.join(rag_qa_path, "models", "bge-m3")
            self.embedding_function = model_registry.get_or_load(
                f"bge-m3:{m3_path}:{self.device}",
                lambda: BGEM3EmbeddingFunction(
                    model_name_or_path=m3_path, use_fp16=(self.device == "cuda"), device=self.device
                ),
            )

        self.dense_dim = self.embedding_function.dim["dense"]
        if client is not None:
            self.client = client
        else:
            from pymilvus import MilvusClient
            self.client = MilvusClient(uri=f"http://{self.host}:{self.port}", db_name=self.database)
            self._create_or_load_collection()

    def _create_or_load_collection(self):
        from pymilvus import DataType

        if not self.client.has_collection(self.collection_name):
            schema = self.client.create_schema(auto_id=False, enable_dynamic_field=True)
            schema.add_field(field_name="id", datatype=DataType.VARCHAR, is_primary=True, max_length=100)
            schema.add_field(field_name="text", datatype=DataType.VARCHAR, max_length=65535)
            schema.add_field(field_name="dense_vector", datatype=DataType.FLOAT_VECTOR, dim=self.dense_dim)
            schema.add_field(field_name="sparse_vector", datatype=DataType.SPARSE_FLOAT_VECTOR)
            schema.add_field(field_name="parent_id", datatype=DataType.VARCHAR, max_length=100)
            schema.add_field(field_name="parent_content", datatype=DataType.VARCHAR, max_length=65535)
            schema.add_field(field_name="source", datatype=DataType.VARCHAR, max_length=50)
            schema.add_field(field_name="timestamp", datatype=DataType.VARCHAR, max_length=50)

            index_params = self.client.prepare_index_params()
            index_params.add_index(
                field_name="dense_vector",
                index_name="dense_index",
                index_type="IVF_FLAT",
                metric_type="IP",
                params={"nlist": 128},
            )
            index_params.add_index(
                field_name="sparse_vector",
                index_name="sparse_index",
                index_type="SPARSE_INVERTED_INDEX",
                metric_type="IP",
                params={"drop_ratio_build": 0.2},
            )
            self.client.create_collection(
                collection_name=self.collection_name, schema=schema, index_params=index_params
            )
        self.client.load_collection(self.collection_name)

    def add_documents(self, documents):
        texts = [doc.page_content for doc in documents]
        embeddings = self.embedding_function(texts)
        data = []
        for i, doc in enumerate(documents):
            src = doc.metadata.get("source", "unknown")
            doc_id = doc.metadata.get("parent_id", str(i))
            pk_seed = f"{src}:{doc_id}:{i}:{doc.page_content}"
            text_hash = hashlib.md5(pk_seed.encode("utf-8")).hexdigest()
            sparse_vector = {}
            row = embeddings["sparse"][[i]]
            for idx, value in zip(row.indices, row.data):
                sparse_vector[idx] = value
            data.append(
                {
                    "id": text_hash,
                    "text": doc.page_content,
                    "dense_vector": embeddings["dense"][i],
                    "sparse_vector": sparse_vector,
                    "parent_id": doc.metadata["parent_id"],
                    "parent_content": doc.metadata["parent_content"],
                    "source": src,
                    "timestamp": doc.metadata.get("timestamp", "unknown"),
                }
            )
        if data:
            self.client.upsert(collection_name=self.collection_name, data=data)
            logger.info(f"已插入或更新 {len(data)} 个文档")

    def hybrid_search_with_rerank(self, query, k=config.RETRIEVAL_K, m=config.CANDIDATE_M, source_filter=None):
        from pymilvus import AnnSearchRequest, WeightedRanker

        filter_expr = validate_source_filter(source_filter)
        query_embeddings = self.embedding_function([query])
        dense_query_vector = query_embeddings["dense"][0]
        row = query_embeddings["sparse"][[0]]
        sparse_query_vector = {idx: val for idx, val in zip(row.indices, row.data)}

        dense_request = AnnSearchRequest(
            data=[dense_query_vector],
            anns_field="dense_vector",
            param={"metric_type": "IP", "params": {"nprobe": 10}},
            limit=k,
            expr=filter_expr,
        )
        sparse_request = AnnSearchRequest(
            data=[sparse_query_vector],
            anns_field="sparse_vector",
            param={"metric_type": "IP", "params": {}},
            limit=k,
            expr=filter_expr,
        )
        results = self.client.hybrid_search(
            collection_name=self.collection_name,
            reqs=[dense_request, sparse_request],
            ranker=WeightedRanker(1.0, 0.7),
            limit=k,
            output_fields=["text", "parent_id", "parent_content", "source", "timestamp"],
        )[0]
        sub_chunks = [self._doc_from_hit(hit["entity"]) for hit in results]
        parent_docs = self._get_unique_parent_docs(sub_chunks)
        if len(parent_docs) < 2:
            return parent_docs[:m]
        pairs = [[query, doc.page_content] for doc in parent_docs]
        scores = self.reranker.predict(pairs)
        return rank_docs_by_scores(scores, parent_docs)[:m]

    def _get_unique_parent_docs(self, sub_chunks):
        parent_contents = set()
        unique_docs = []
        for chunk in sub_chunks:
            parent_content = chunk.metadata.get("parent_content", chunk.page_content)
            if parent_content and parent_content not in parent_contents:
                parent_contents.add(parent_content)
                unique_docs.append(Document(page_content=parent_content, metadata=chunk.metadata))
        return unique_docs

    def _doc_from_hit(self, hit):
        return Document(
            page_content=hit.get("text"),
            metadata={
                "parent_id": hit.get("parent_id"),
                "parent_content": hit.get("parent_content"),
                "source": hit.get("source"),
                "timestamp": hit.get("timestamp"),
            },
        )
