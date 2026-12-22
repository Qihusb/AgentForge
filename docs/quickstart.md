# 快速启动

## 依赖与配置

Python 3.10+；前端使用 Node.js 和 npm。复制根目录 `.env.example` 为 `.env`，填写兼容 OpenAI Chat Completions 的服务地址、模型名与密钥。多模型配置使用 `LLM_MODELS` JSON 数组；具体字段见示例。不要提交真实密钥。服务必须支持项目所使用的推理参数和流式 usage。

Windows PowerShell 激活虚拟环境：`.\.venv\Scripts\Activate.ps1`；Linux/macOS：`source .venv/bin/activate`。

```bash
python -m venv .venv
# 激活后
python -m pip install -e ".[dev]"
```

Windows 下先在 `frontend` 目录运行一次 `npm ci`，然后在项目根目录运行 `.\start.cmd`。脚本会分别打开前后端窗口，并自动激活后端虚拟环境。

Linux/macOS 下激活虚拟环境后运行 `python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000`，另开终端运行 `cd frontend && npm ci && npm run dev`。打开 Vite 给出的地址。开发服务器将 /api 代理到 127.0.0.1:8000。数据库首次使用时自动创建于 `data/projects.sqlite3`；备份前停止后端。

向量检索与重排：安装 `python -m pip install -e ".[rag]"`，按 `.env.example` 设置本地 Embedding 和 Reranker 目录并更新索引。设备可通过 `RAG_DEVICE` 和 `RAG_RERANKER_DEVICE` 选择；CUDA 需要对应的 PyTorch 和驱动。模型不存在或指纹变化时，改用 BM25 并关闭重排，或配置模型后重建索引。首次加载耗时可能较长。

如连接失败，检查模型地址、密钥和服务协议；索引不可用时查看项目状态和后端日志；前端无法访问 API 时检查后端端口。修改配置后重启后端。不要将面向本机的服务直接暴露到不可信网络。
