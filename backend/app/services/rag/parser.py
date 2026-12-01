"""文档解析：多格式 → 纯文本。"""
from pathlib import Path


def parse(file_path: str, file_type: str) -> str:
    """按文件类型解析为纯文本。"""
    file_type = file_type.lower()
    if file_type in ("md", "txt", "markdown"):
        return Path(file_path).read_text(encoding="utf-8", errors="ignore")
    if file_type == "pdf":
        from pypdf import PdfReader

        reader = PdfReader(file_path)
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(pages)
    if file_type == "docx":
        from docx import Document as DocxDocument

        doc = DocxDocument(file_path)
        return "\n\n".join(p.text for p in doc.paragraphs)
    raise ValueError(f"不支持的文件类型: {file_type}")


def detect_type(filename: str) -> str:
    """从文件名后缀推断类型（如 pdf / docx / md / txt）。"""
    return Path(filename).suffix.lower().lstrip(".")
