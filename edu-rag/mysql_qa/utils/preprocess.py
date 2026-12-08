import jieba
from base import logger


def preprocess_text(text: str) -> list[str]:
    logger.debug("开始预处理文本")
    return jieba.lcut(text.lower())
