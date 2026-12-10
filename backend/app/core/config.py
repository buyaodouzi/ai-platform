"""应用配置：通过环境变量 / .env 文件加载。"""

from functools import lru_cache

from pydantic import model_validator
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
    # 遗忘机制：记忆过期/容量淘汰（0 表示禁用对应机制）
    memory_ttl_days: int = 0
    memory_max_per_user: int = 0

    # Embedding（阿里云 DashScope，OpenAI 兼容协议）
    dashscope_api_key: str = ""
    embedding_model: str = "text-embedding-v4"
    embedding_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    embedding_dimensions: int = 1024

    # 向量库（Qdrant）
    qdrant_host: str = "127.0.0.1"
    qdrant_port: int = 6333
    qdrant_collection: str = "documents"

    # 模型路由（按查询复杂度路由到便宜/强模型，降本）
    model_router_enabled: bool = False
    model_router_simple_model: str = "deepseek-v4-flash"
    model_router_complex_model: str = "deepseek-chat"
    # 判为「复杂」的查询最小长度（字符）；短查询默认走便宜模型
    model_router_complex_min_len: int = 40

    # 语义缓存（按查询向量相似度命中缓存，避免重复调用 LLM）
    semantic_cache_enabled: bool = False
    semantic_cache_threshold: float = 0.95
    semantic_cache_collection: str = "semantic_cache"

    # 成本账单（按 token 单价计算每次调用成本，落库并汇总）
    cost_billing_enabled: bool = True

    # 联网搜索（Agent 工具 web_search；默认走 DuckDuckGo 无需 key）
    web_search_enabled: bool = True
    web_search_max_results: int = 5

    # 内部知识库检索（Agent 工具 kb_retrieve；调管理后台 /retrieve 接口）
    kb_retrieve_enabled: bool = True
    kb_retrieve_top_k: int = 5

    # 语音（TTS/ASR，阿里云 DashScope 兼容模式；密钥复用 DASHSCOPE_API_KEY）
    speech_tts_model: str = "qwen-tts"
    speech_tts_voice: str = "Cherry"
    speech_asr_model: str = "qwen-audio-asr"

    # 多模态视觉理解（图片转文字描述，阿里云 DashScope 兼容模式；密钥复用 DASHSCOPE_API_KEY）
    vision_model: str = "qwen-vl-plus"

    @property
    def database_url(self) -> str:
        return (
            f"mysql+aiomysql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}?charset=utf8mb4"
        )

    @model_validator(mode="after")
    def _validate_prod_secrets(self) -> "Settings":
        """生产环境（debug=false）强制校验 SECRET_KEY 非默认值，防止弱密钥上线。"""
        if self.debug:
            return self
        if self.secret_key in {"", "change-me-in-production"}:
            raise ValueError(
                "生产环境（debug=false）禁止使用默认 SECRET_KEY，请设置环境变量 SECRET_KEY"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
