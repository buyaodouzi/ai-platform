"""pytest 配置：确保 backend 目录在 sys.path 上，`app` 包可被 import。"""
import os
import sys

_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND not in sys.path:
    sys.path.insert(0, _BACKEND)
