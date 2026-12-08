import os
import re
import threading
from pathlib import Path
from typing import Any

import yaml

_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-?([^}]*))?\}")


def interpolate(value: Any) -> Any:
    """Replace ${VAR} / ${VAR:-default} anywhere inside strings (recursively)."""
    if isinstance(value, str):
        def repl(m: re.Match) -> str:
            env = os.environ.get(m.group(1))
            if env is not None and env != "":
                return env
            return m.group(2) if m.group(2) is not None else ""
        return _ENV_RE.sub(repl, value)
    if isinstance(value, dict):
        return {k: interpolate(v) for k, v in value.items()}
    if isinstance(value, list):
        return [interpolate(v) for v in value]
    return value


class ConfigManager:
    """Thread-safe YAML config with dot-path access and env interpolation."""

    def __init__(self, data: dict | None = None):
        self._lock = threading.RLock()
        self._data: dict = data or {}

    @classmethod
    def from_yaml(cls, path: str | Path) -> "ConfigManager":
        p = Path(path)
        data = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
        return cls(interpolate(data or {}))

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            node: Any = self._data
            for part in key.split("."):
                if isinstance(node, dict) and part in node:
                    node = node[part]
                else:
                    return default
            if node is None or node == "":
                return default
            return node

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            node = self._data
            parts = key.split(".")
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value

    def require_keys(self, *keys: str) -> None:
        missing = [k for k in keys if self.get(k) in (None, "")]
        if missing:
            raise RuntimeError(f"Missing required config keys: {', '.join(missing)}")
