"""配置校验单测：生产环境禁止默认 SECRET_KEY。"""
import pytest

from app.core.config import Settings


def test_prod_rejects_default_secret_key():
    with pytest.raises(ValueError):
        Settings(_env_file=None, debug=False, secret_key="change-me-in-production")


def test_prod_rejects_empty_secret_key():
    with pytest.raises(ValueError):
        Settings(_env_file=None, debug=False, secret_key="")


def test_prod_accepts_strong_secret_key():
    s = Settings(_env_file=None, debug=False, secret_key="a-real-production-secret")
    assert s.debug is False


def test_dev_allows_default_secret_key():
    # 开发环境不强制，避免本地启动被拦
    s = Settings(_env_file=None, debug=True, secret_key="change-me-in-production")
    assert s.debug is True
