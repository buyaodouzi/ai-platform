"""app/services/vision.py —— 多模态理解：把图片转成视觉模型的文字描述，供对话主流程使用。

设计原则：
- 对话主模型（DeepSeek 等）大多只吃文本，图片不能直接进 chat/completions；
- 这里用阿里云 DashScope 的 qwen-vl 系列（OpenAI 兼容协议）把图片「理解」成一段文字，
  再注入对话上下文，让文本模型也能「看图」；
- fail-open：模型不可用 / 无 key / 网络异常时返回 None，由调用方降级为纯文本交互。
"""
from __future__ import annotations

import httpx

from app.core.config import settings

_DASHSCOPE_COMPAT = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def _api_key() -> str:
    return settings.dashscope_api_key or ""


async def describe_image(
    image: str,
    question: str | None = None,
    *,
    model: str | None = None,
    timeout: float = 120.0,
) -> str | None:
    """把一张图片转成文字描述；失败返回 None。

    image：base64 data URL（data:image/png;base64,...）或原始 base64 串；
    question：可选的追问，让视觉模型围绕问题描述图片。
    """
    key = _api_key()
    if not key or not image:
        return None

    # 兼容原始 base64：不带 data: 前缀时自动补全为 data URL
    url = image if image.startswith("data:") else f"data:image/png;base64,{image}"

    prompt = (
        "请详细描述这张图片的内容，包括其中的文字、主体、布局与关键信息。"
        if not question
        else f"请针对以下问题描述这张图片的相关内容，提取回答问题所需的信息：{question}"
    )

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                f"{_DASHSCOPE_COMPAT}/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "model": model or getattr(settings, "vision_model", "qwen-vl-plus"),
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "image_url", "image_url": {"url": url}},
                                {"type": "text", "text": prompt},
                            ],
                        }
                    ],
                },
            )
            resp.raise_for_status()
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return None
    if resp.status_code != 200:
        return None
    data = resp.json()
    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None
    if isinstance(text, list):
        # 部分 VL 模型返回多段 content，拼成一段
        text = "".join(
            seg.get("text", "") if isinstance(seg, dict) else str(seg) for seg in text
        )
    return (text or "").strip() or None


async def build_user_content(text: str, image_base64: str | None) -> str:
    """把可选的图片转成文字描述并拼接进用户消息；无图 / 失败时原样返回文本。

    描述被持久化进消息内容，保证后续轮次也能「记得」图片信息。
    """
    if not image_base64:
        return text
    desc = await describe_image(image_base64, question=text or None)
    if not desc:
        return text
    marker = "[用户上传图片的内容]"
    if text.strip():
        return f"{marker}\n{desc}\n\n[用户文字]\n{text}"
    return f"{marker}\n{desc}"


__all__ = ["describe_image", "build_user_content"]
