# 模型注册表：管理模型配置、对应客户端及其生命周期。
'''
LLM模型注册表（ModelRegistry）
统一管理多个大模型实例的配置 + 对应的 LLMClient 客户端，
对外提供根据 model_id 快速拿到模型配置和客户端的能力，同时支持异步关闭所有客户端连接
'''


from backend.config import ModelConfig, Settings
from backend.core.llm.client import LLMClient


# 维护可用模型与客户端的映射，并支持按标识查找。
class ModelRegistry:
    # 读取模型配置，为每个模型创建对应的客户端。
    def __init__(self, settings: Settings):
        self.models = {model.id: model for model in settings.available_models()}
        self.default_id = settings.default_model_id()
        self.clients = {
            model.id: LLMClient(settings.model_copy(update={
                "llm_base_url": model.base_url,
                "llm_api_key": model.api_key.get_secret_value(),
            }))
            for model in self.models.values()
        }

    # 根据模型标识或默认配置返回模型及其客户端。
    def resolve(self, model_id: str | None) -> tuple[ModelConfig, LLMClient]:
        key = model_id if model_id is not None else self.default_id
        if key not in self.models:
            raise KeyError(key)
        return self.models[key], self.clients[key]

    # 逐一关闭所有模型客户端的连接。
    async def aclose(self) -> None:
        for client in self.clients.values():
            await client.aclose()
