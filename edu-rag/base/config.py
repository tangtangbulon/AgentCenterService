import configparser
import json
import os

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_INI = os.path.join(_PROJECT_ROOT, "config.ini")


def _env_or(env_key: str, default):
    val = os.environ.get(env_key)
    return val if (val is not None and val != "") else default


class Config:
    def __init__(self, config_file: str = _DEFAULT_INI):
        self.config = configparser.ConfigParser()
        self.config.read(config_file, encoding="utf-8")

        self.MYSQL_HOST = _env_or("MYSQL_HOST", self.config.get("mysql", "host", fallback="127.0.0.1"))
        self.MYSQL_PORT = int(_env_or("MYSQL_PORT", self.config.getint("mysql", "port", fallback=3306)))
        self.MYSQL_USER = _env_or("MYSQL_USER", self.config.get("mysql", "user", fallback="root"))
        self.MYSQL_PASSWORD = _env_or("MYSQL_PASSWORD", self.config.get("mysql", "password", fallback=""))
        self.MYSQL_DATABASE = _env_or("MYSQL_DATABASE", self.config.get("mysql", "database", fallback="subjects_kg"))

        self.REDIS_HOST = _env_or("REDIS_HOST", self.config.get("redis", "host", fallback="127.0.0.1"))
        self.REDIS_PORT = int(_env_or("REDIS_PORT", self.config.getint("redis", "port", fallback=6379)))
        self.REDIS_PASSWORD = _env_or("REDIS_PASSWORD", self.config.get("redis", "password", fallback="")) or None
        self.REDIS_DB = int(_env_or("REDIS_DB", self.config.getint("redis", "db", fallback=0)))

        self.MILVUS_HOST = _env_or("MILVUS_HOST", self.config.get("milvus", "host", fallback="127.0.0.1"))
        self.MILVUS_PORT = _env_or("MILVUS_PORT", self.config.get("milvus", "port", fallback="19530"))
        self.MILVUS_DATABASE_NAME = _env_or(
            "MILVUS_DATABASE_NAME", self.config.get("milvus", "database_name", fallback="itcast")
        )
        self.MILVUS_COLLECTION_NAME = _env_or(
            "MILVUS_COLLECTION_NAME", self.config.get("milvus", "collection_name", fallback="edurag_final")
        )

        self.LLM_MODEL = _env_or("LLM_MODEL", self.config.get("llm", "model", fallback="qwen-max"))
        api_key = self.config.get("llm", "dashscope_api_key", fallback="")
        if api_key.startswith("${") and api_key.endswith("}"):
            api_key = os.getenv(api_key[2:-1], "")
        self.DASHSCOPE_API_KEY = _env_or("DASHSCOPE_API_KEY", _env_or("ALIYUN_API_KEY", api_key))
        self.DASHSCOPE_BASE_URL = _env_or(
            "DASHSCOPE_BASE_URL",
            self.config.get("llm", "dashscope_base_url", fallback="https://dashscope.aliyuncs.com/compatible-mode/v1"),
        )

        self.PARENT_CHUNK_SIZE = self.config.getint("retrieval", "parent_chunk_size", fallback=1200)
        self.CHILD_CHUNK_SIZE = self.config.getint("retrieval", "child_chunk_size", fallback=300)
        self.CHUNK_OVERLAP = self.config.getint("retrieval", "chunk_overlap", fallback=50)
        self.RETRIEVAL_K = self.config.getint("retrieval", "retrieval_k", fallback=5)
        self.CANDIDATE_M = self.config.getint("retrieval", "candidate_m", fallback=2)

        self.CUSTOMER_SERVICE_PHONE = self.config.get("app", "customer_service_phone", fallback="")
        raw_sources = _env_or(
            "VALID_SOURCES",
            self.config.get("app", "valid_sources", fallback='["ai", "java", "test", "ops", "bigdata", "tj"]'),
        )
        self.VALID_SOURCES = json.loads(raw_sources) if isinstance(raw_sources, str) else list(raw_sources)
        self.LOG_FILE = self.config.get("logger", "log_file", fallback="logs/app.log")
        self.DEVICE = _env_or("EDU_RAG_DEVICE", "")

        self.AC_PORT = int(_env_or("AC_PORT", self.config.getint("ac", "port", fallback=18077)))
        self.AC_HOST = _env_or("AC_HOST", self.config.get("ac", "host", fallback="0.0.0.0"))

        self.NACOS_ENABLED = str(_env_or("NACOS_ENABLED", self.config.get("nacos", "enabled", fallback="true"))).lower() != "false"
        self.NACOS_SERVER_ADDR = _env_or("NACOS_SERVER_ADDR", self.config.get("nacos", "server-addr", fallback="127.0.0.1:8848"))
        self.NACOS_USERNAME = _env_or("NACOS_USERNAME", self.config.get("nacos", "username", fallback="nacos"))
        self.NACOS_PASSWORD = _env_or("NACOS_PASSWORD", self.config.get("nacos", "password", fallback=""))
        self.NACOS_DISCOVERY_NAME = _env_or("NACOS_DISCOVERY_NAME", self.config.get("nacos", "discovery_name", fallback="edu-rag-server"))
        self.NACOS_DISCOVERY_NAMESPACE = _env_or("NACOS_NAMESPACE", self.config.get("nacos", "discovery_namespace", fallback="public"))
        self.NACOS_DISCOVERY_GROUP = _env_or("NACOS_GROUP", self.config.get("nacos", "discovery_group", fallback="DEFAULT_GROUP"))
        self.NACOS_DISCOVERY_IP = _env_or("NACOS_DISCOVERY_IP", self.config.get("nacos", "discovery_ip", fallback="127.0.0.1"))


config = Config()
