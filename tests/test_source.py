"""接入自检：配置指错库时必须**起不来**，而不是带病运行（约束表 C3）。

旧系统在这里失过手：画像读 A 库、执行跑 B 库，SQL 带着错误的类型假设，
执行成功但结果全错，全程零报错。这类错误一旦放过，后面每个阶段都难查。
"""

from __future__ import annotations

import pytest

from config.settings import Settings, settings
from db.session import DbIdentityMismatch, dispose_all
from profile.crypto import decrypt, encrypt
from profile.source import SourceUnreachable, assert_ready, check_source


def test_encrypt_roundtrip_hides_plaintext() -> None:
    uri = "mysql://root:p@ssw0rd@127.0.0.1:3306/business_v2"
    token = encrypt(uri)
    assert "p@ssw0rd" not in token
    assert decrypt(token) == uri


def test_ciphertext_changes_every_time() -> None:
    """同一明文两次加密应不同（Fernet 带随机 IV），否则能从密文比较出"两个库一样"。"""
    assert encrypt("x") != encrypt("x")


def test_identity_mismatch_raises(monkeypatch) -> None:
    """把执行库指到另一个已存在的库上 —— 必须报"画像≠执行"，不能继续。"""
    dispose_all()
    monkeypatch.setattr(settings, "mysql_database", "shop_db")
    with pytest.raises((DbIdentityMismatch, SourceUnreachable)):
        assert_ready()
    dispose_all()


def test_check_source_reports_warnings_for_privileged_account() -> None:
    dispose_all()
    c = check_source()
    assert c.reachable and c.server_version
    if not c.readonly:
        assert c.warnings, "写权限账号必须给出明确告警，不能静默"
    dispose_all()


def test_db_identity_excludes_password() -> None:
    s = Settings(mysql_password="top-secret-pwd", mysql_database="business_v2")
    assert "top-secret-pwd" not in s.db_identity()
