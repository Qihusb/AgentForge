from functools import lru_cache
from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelConfig(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    base_url: str = Field(min_length=1)
    api_key: SecretStr
    model: str = Field(min_length=1)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    llm_base_url: str = "https://api.deepseek.com"
    llm_api_key: str = Field(default="", repr=False)
    llm_model: str = "deepseek-flash"
    llm_models: list[ModelConfig] = Field(default_factory=list, repr=False)
    llm_default_model: str = ""
    llm_timeout_seconds: float = 30
    llm_max_concurrency: int = 5
    log_dir: str = "logs"

    @model_validator(mode="after")
    def validate_models(self):
        ids = [item.id for item in self.available_models()]
        if len(ids) != len(set(ids)):
            raise ValueError("模型 ID 不能重复")
        if self.llm_default_model and self.llm_default_model not in ids:
            raise ValueError("LLM_DEFAULT_MODEL 必须是已配置的模型 ID")
        return self

    def available_models(self) -> list[ModelConfig]:
        if self.llm_models:
            return self.llm_models
        return [ModelConfig(id=self.llm_model, name=self.llm_model, base_url=self.llm_base_url,
                            api_key=SecretStr(self.llm_api_key), model=self.llm_model)]

    def default_model_id(self) -> str:
        return self.llm_default_model or self.available_models()[0].id


@lru_cache
def get_settings() -> Settings:
    return Settings()
