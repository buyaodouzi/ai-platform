"""文档切分：递归字符切分（中文适配）。"""
from langchain_text_splitters import RecursiveCharacterTextSplitter

_splitter = RecursiveCharacterTextSplitter(
    separators=["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""],
    chunk_size=600,
    chunk_overlap=60,
)


def split_text(text: str) -> list[str]:
    """递归切分，返回非空切片列表。"""
    return [c for c in _splitter.split_text(text) if c.strip()]
