import asyncio
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable


def detect_device(preferred: str = "") -> str:
    if preferred:
        return preferred
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


class ModelRegistry:
    """Thread-safe lazy singleton registry for heavy ML models + bounded inference concurrency."""

    def __init__(self, max_workers: int | None = None, max_concurrent: int | None = None):
        workers = max_workers or int(os.environ.get("EDU_RAG_WORKERS", "2"))
        conc = max_concurrent or int(os.environ.get("EDU_RAG_MAX_CONCURRENT", "4"))
        self._lock = threading.RLock()
        self._models: dict[str, Any] = {}
        self.executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="edu-rag-infer")
        self._semaphore: asyncio.Semaphore | None = None
        self._max_concurrent = conc

    def get_or_load(self, key: str, loader: Callable[[], Any]) -> Any:
        if key in self._models:
            return self._models[key]
        with self._lock:
            if key not in self._models:
                self._models[key] = loader()
            return self._models[key]

    @property
    def semaphore(self) -> asyncio.Semaphore:
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(self._max_concurrent)
        return self._semaphore

    async def run_inference(self, fn: Callable[..., Any], *args, **kwargs) -> Any:
        loop = asyncio.get_running_loop()
        async with self.semaphore:
            return await loop.run_in_executor(self.executor, lambda: fn(*args, **kwargs))

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False)


model_registry = ModelRegistry()
