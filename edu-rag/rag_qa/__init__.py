# Lazy exports so importing rag_qa does not eagerly load PyTorch/Milvus models.
__all__ = ["VectorStore", "RAGSystem"]


def __getattr__(name: str):
    if name == "VectorStore":
        from .core.vector_store import VectorStore
        return VectorStore
    if name == "RAGSystem":
        from .core.new_rag_system import RAGSystem
        return RAGSystem
    raise AttributeError(name)
