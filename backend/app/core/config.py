"""应用配置：通过环境变量 / .env 文件加载。"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 应用
    app_name: str = "AI Platform"
    api_v1_prefix: str = "/api/v1"
    debug: bool = True

    # 安全
    secret_key: str = "change-me-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7

    # 数据库
    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_user: str = "ai_platform"
    db_password: str = "ai_platform_pass"
    db_name: str = "ai_platform"

    # CORS
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # DeepSeek（密钥通过环境变量 DEEPSEEK_API_KEY 注入，见 backend/.env）
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"

    # Agent（LangGraph 推理循环）
    agent_model: str = "deepseek-chat"
    agent_temperature: float = 0.0

    # LangGraph checkpoint 持久化（SQLite；模型A 每用户 Pod 落 PVC /data）
    checkpoint_db_path: str = "./data/checkpoints.db"

    # 应用级 SQLite 持久化（会话 conversations + 消息 messages + 审批草稿 pending_approvals；模型A 落 PVC /data）
    data_db_path: str = "./data/app.db"

    # 上下文裁剪（trim）：token 预算 + Last-N 消息数硬上限
    context_max_tokens: int = 16000
    context_max_messages: int = 50

    # 长期记忆（滚动摘要）：消息数超过 trigger 时，把「最近窗口之外」的旧消息
    # 压缩成记忆摘要，后续每轮作为 system 消息前置；recent_keep = 保留原文的最近条数。
    memory_enabled: bool = True
    memory_trigger_count: int = 40
    memory_recent_keep: int = 20
    # 语义召回（跨会话）：每轮把当前 query 向量化，从 Qdrant 召回该用户历史会话
    # 的 top_k 条记忆摘要，作为额外 system 记忆注入（fail-open）。
    memory_recall_top_k: int = 3

    # Embedding（阿里云 DashScope，OpenAI 兼容协议）
    dashscope_api_key: str = ""
    embedding_model: str = "text-embedding-v4"
    embedding_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    embedding_dimensions: int = 1024

    # 向量库（Qdrant）
    qdrant_host: str = "127.0.0.1"
    qdrant_port: int = 6333
    qdrant_collection: str = "documents"

    @property
    def database_url(self) -> str:
        return (
            f"mysql+aiomysql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}?charset=utf8mb4"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
