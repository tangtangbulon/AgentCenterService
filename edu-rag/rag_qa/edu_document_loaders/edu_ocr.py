import threading

_OCR_LOCK = threading.Lock()
_OCR_INSTANCE = None


def _has_cuda() -> bool:
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:
        return False


def get_ocr(use_cuda: bool | None = None):
    global _OCR_INSTANCE
    if _OCR_INSTANCE is not None:
        return _OCR_INSTANCE
    with _OCR_LOCK:
        if _OCR_INSTANCE is not None:
            return _OCR_INSTANCE
        cuda = _has_cuda() if use_cuda is None else use_cuda
        try:
            from rapidocr_paddle import RapidOCR
            _OCR_INSTANCE = RapidOCR(det_use_cuda=cuda, cls_use_cuda=cuda, rec_use_cuda=cuda)
        except ImportError:
            from rapidocr_onnxruntime import RapidOCR
            _OCR_INSTANCE = RapidOCR()
        return _OCR_INSTANCE
