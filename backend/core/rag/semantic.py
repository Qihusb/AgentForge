"""可选本地语义模型，不会自动下载模型。"""
'''
本地 Embedding 嵌入模型 + Reranker 重排模型的加载与推理封装模块
对应知识点：Embedding、Rerank、异常降级、模型缓存、显存控制
'''

import os
import logging
import threading
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

# 自定义异常类，继承RuntimeError，整个模块核心异常：模型路径错误、CUDA不可用、显存爆了、模型加载失败、全部抛这个异常，上层可以捕获，做降级（只用BM25）
class ModelUnavailable(RuntimeError):
    pass

# 拿到本地模型及检验路径是否存在
def model_path(name):
    from dotenv import dotenv_values
    value = (os.environ.get(name) or dotenv_values('.env').get(name) or '').strip()
    if not value or not Path(value).is_dir():
        raise ModelUnavailable(f'{name} 未配置为有效的本地模型目录')
    return str(Path(value).resolve())

# 解析.env中RAG_DEVICE配置，校验设备参数并判断CUDA可用性，最终返回推理设备
def embedding_device():
    from dotenv import dotenv_values
    value = (os.environ.get('RAG_DEVICE') or dotenv_values('.env').get('RAG_DEVICE') or 'auto').strip().lower()
    if value not in ('auto', 'cpu', 'cuda'):
        raise ModelUnavailable('RAG_DEVICE 只能为 auto、cpu 或 cuda')
    import torch
    if value == 'cuda' and not torch.cuda.is_available():
        raise ModelUnavailable('RAG_DEVICE=cuda，但当前 PyTorch 无法使用 CUDA')
    return 'cuda' if value != 'cpu' and torch.cuda.is_available() else 'cpu'

_embedding_lock = threading.Lock()
_embedding_models = OrderedDict()

# 线程安全加载 embedding 模型，使用 LRU 缓存最多保留2个模型，命中缓存直接复用，加载失败包装为模型异常。
def embedding_model(path, progress=None):
    def report(stage):
        if progress: progress(stage, 0, 0, None)
    if _embedding_lock.locked(): report('embedding_wait')
    with _embedding_lock:
        if path in _embedding_models:
            _embedding_models.move_to_end(path)
            report('embedding_cached')
            return _embedding_models[path]
        try:
            report('embedding_import')
            from sentence_transformers import SentenceTransformer
            report('embedding_device_check')
            device = embedding_device()
            logger.info('Embedding 推理设备: %s', device)
            report('embedding_load_model')
            model = SentenceTransformer(path, local_files_only=True, device=device)
            _embedding_models[path] = model
            while len(_embedding_models) > 2: _embedding_models.popitem(last=False)
            return model
        except Exception as exc:
            if isinstance(exc, ModelUnavailable): raise
            raise ModelUnavailable('无法加载本地 Embedding 模型，请检查依赖、显存和模型目录') from exc

# 读取配置判断是否开启 embedding 模型服务启动预加载
def preloading_enabled():
    from dotenv import dotenv_values
    value = (os.environ.get('RAG_PRELOAD_EMBEDDING') or dotenv_values('.env').get('RAG_PRELOAD_EMBEDDING') or 'false').strip().lower()
    return value in ('1', 'true', 'yes', 'on')

# 后台尝试预加载embedding模型
def preload_embedding():
    try:
        embedding_model(model_path('RAG_EMBEDDING_MODEL'))
        logger.info('Embedding 模型后台预加载完成')
    except Exception:
        logger.exception('Embedding 模型后台预加载失败，后续检索仍会尝试加载')

# 读取并校验 RAG_RERANER_DEVICE 配置，支持 auto/cpu/cuda，检测CUDA可用性后返回最终重排推理设备
def reranker_device():
    from dotenv import dotenv_values
    value = (os.environ.get('RAG_RERANKER_DEVICE') or dotenv_values('.env').get('RAG_RERANKER_DEVICE') or 'cpu').strip().lower()
    if value not in ('auto', 'cpu', 'cuda'): raise ModelUnavailable('RAG_RERANKER_DEVICE 只能为 auto、cpu 或 cuda')
    if value == 'cpu': return 'cpu'
    import torch
    if value == 'cuda' and not torch.cuda.is_available(): raise ModelUnavailable('RAG_RERANKER_DEVICE=cuda，但当前 PyTorch 无法使用 CUDA')
    return 'cuda' if torch.cuda.is_available() else 'cpu'

_reranker_lock = threading.Lock()
@lru_cache(maxsize=2)
# 带缓存加载 CrossEncoder 重排模型，本地读取不联网，固定最大序列长度512
def _load_reranker(path, device):
    from sentence_transformers import CrossEncoder
    return CrossEncoder(path, local_files_only=True, device=device, max_length=512)

# 线程安全加载重排模型，读取目标设备
def reranker_model(path):
    device = reranker_device()
    try:
        with _reranker_lock:
            model = _load_reranker(path, device)
        logger.info('Reranker 推理设备: %s', device)
        return model
    except Exception as exc:
        if 'out of memory' in str(exc).lower(): raise ModelUnavailable('重排模型显存不足，请关闭其他 GPU 程序或设置 RAG_RERANKER_DEVICE=cpu') from exc
        raise ModelUnavailable('无法加载本地 Reranker 模型，请检查依赖、设备和模型目录') from exc

# 通用重排打分函数
def _predict_reranker(model, pairs):
    try: return model.predict(pairs, batch_size=1, show_progress_bar=False).tolist()
    except RuntimeError as exc:
        if 'out of memory' in str(exc).lower(): raise ModelUnavailable('重排推理显存不足，请减少显存占用或设置 RAG_RERANKER_DEVICE=cpu') from exc
        raise

# 加载embedding模型批量向量化文本
def embed(texts):
    model = embedding_model(model_path('RAG_EMBEDDING_MODEL'))
    try:
        return model.encode(texts, batch_size=2 if model.device.type == 'cuda' else 8, normalize_embeddings=True, show_progress_bar=False).tolist()
    except RuntimeError as exc:
        if 'out of memory' in str(exc).lower():
            raise ModelUnavailable('Embedding 显存不足，请关闭其他 GPU 程序或设置 RAG_DEVICE=cpu') from exc
        raise

# 获取重排模型，组装query-text候选对，调用打分函数返回相似度分数列表
def rerank(query, texts):
    model = reranker_model(model_path('RAG_RERANKER_MODEL'))
    return _predict_reranker(model, [(query, text) for text in texts])

# 分批向量化文本，通过回调上报 embedding 阶段进度
def embed_progress(texts, progress):
    import time
    progress('loading_embedding', 0, 0, None)
    model = embedding_model(model_path('RAG_EMBEDDING_MODEL'))
    output = []
    start = time.monotonic()
    for i in range(0, len(texts), 8):
        output.extend(model.encode(texts[i:i+8], batch_size=2 if model.device.type == 'cuda' else 8, normalize_embeddings=True, show_progress_bar=False).tolist())
        done = len(output)
        progress('embedding', done, len(texts), (time.monotonic()-start)*(len(texts)-done)/done)
    return output

# 逐个候选做重排打分，带上设备标识上报重排进度，同步计算预估耗时
def rerank_progress(query, texts, progress):
    import time
    progress('loading_reranker', 0, 0, None)
    model = reranker_model(model_path('RAG_RERANKER_MODEL'))
    scores = []
    start = time.monotonic()
    device = getattr(getattr(model, 'device', None), 'type', None)
    stage = 'reranking_' + device if device in ('cpu', 'cuda') else 'reranking'
    progress(stage, 0, len(texts), None)
    for i in range(len(texts)):
        scores.extend(_predict_reranker(model, [(query, texts[i])]))
        done = len(scores)
        progress(stage, done, len(texts), (time.monotonic()-start)*(len(texts)-done)/done)
    return scores

# 基于 embedding 模型路径、核心文件大小和修改时间计算哈希，用来判断 embedding模型是否变更
def embedding_fingerprint():
    import hashlib
    path = Path(model_path('RAG_EMBEDDING_MODEL'))
    digest = hashlib.sha256(str(path).encode('utf-8'))
    for name in ('config.json', 'modules.json', 'sentence_bert_config.json', 'tokenizer_config.json', 'model.safetensors', 'pytorch_model.bin'):
        file = path / name
        if file.is_file():
            stat = file.stat()
            digest.update(f'{name}:{stat.st_size}:{stat.st_mtime_ns}'.encode())
    return digest.hexdigest()
