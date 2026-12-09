"""security.py 单测：bcrypt 哈希 + JWT 签发/解析。"""
from datetime import timedelta

import jwt
import pytest

from app.core import security


def test_hash_verify_roundtrip():
    h = security.hash_password("secret123")
    assert security.verify_password("secret123", h) is True
    assert security.verify_password("wrong", h) is False


def test_create_decode_token_roundtrip():
    token = security.create_access_token("42")
    payload = security.decode_access_token(token)
    assert payload["sub"] == "42"


def test_token_subject_int_cast_to_str():
    token = security.create_access_token(123)
    assert security.decode_access_token(token)["sub"] == "123"


def test_decode_expired_token():
    token = security.create_access_token("1", expires_delta=timedelta(seconds=-1))
    with pytest.raises(jwt.ExpiredSignatureError):
        security.decode_access_token(token)


def test_decode_wrong_key():
    token = security.create_access_token("1")
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(token, "wrong-secret", algorithms=[security.settings.algorithm])
