import json
import redis

from base import config, logger


class RedisClient:
    def __init__(self, client=None):
        self.logger = logger
        if client is not None:
            self.client = client
        else:
            self.client = redis.StrictRedis(
                host=config.REDIS_HOST,
                port=config.REDIS_PORT,
                password=config.REDIS_PASSWORD,
                db=config.REDIS_DB,
                decode_responses=True,
                socket_connect_timeout=5.0,
                socket_timeout=5.0,
            )
            self.client.ping()
            self.logger.info("Redis 连接成功")

    def set_data(self, key: str, value, ttl: int | None = 3600):
        try:
            payload = json.dumps(value, ensure_ascii=False)
            if ttl:
                self.client.set(key, payload, ex=ttl)
            else:
                self.client.set(key, payload)
        except redis.RedisError as e:
            self.logger.error(f"Redis 存储失败: {e}")

    def get_data(self, key: str):
        try:
            data = self.client.get(key)
            return json.loads(data) if data else None
        except (redis.RedisError, json.JSONDecodeError) as e:
            self.logger.error(f"Redis 获取失败: {e}")
            return None

    def get_answer(self, query: str):
        try:
            raw = self.client.get(f"answer:{query}")
            if not raw:
                return None
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return raw
        except redis.RedisError as e:
            self.logger.error(f"Redis 查询失败: {e}")
            return None
