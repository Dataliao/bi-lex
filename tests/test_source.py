"""接入自检：执行库永远跟着配置走，画像不会跨库复用（约束表 C3）。

旧系统在这里失过手：画像读 A 库、执行跑 B 库，SQL 带着错误的类型假设，
执行成功但结果全错，全程零报错。这类错误一旦放过，后面每个阶段都难查。

2026-11 语义修正：旧实现是"登记表里没有当前库的身份就拒绝启动"，
结果把 MYSQL_DATABASE 切到新库后服务直接起不来 —— 配置是对的、代码在挡路。
现在 C3 由 `profile.service.latest_schema_id()` 按库身份过滤来保证，
`prof_source` 只负责留痕（旧库登记降级 stale），切换不再需要人工清表。
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from config.settings import Settings, settings
from db.models import ProfSnapshot, ProfSource
from db.session import dispose_all, system_session
from profile.crypto import decrypt, encrypt
from profile.service import latest_schema_id
from profile.source import SourceUnreachable, assert_ready, check_source


def test_encrypt_roundtrip_hides_plaintext() -> None:
    uri = "mysql://root:p@ssw0rd@127.0.0.1:3306/business_v2"
    token = encrypt(uri)
    assert "p@ssw0rd" not in token
    assert decrypt(token) == uri


def test_ciphertext_changes_every_time() -> None:
    """同一明文两次加密应不同（Fernet 带随机 IV），否则能从密文比较出"两个库一样"。"""
    assert encrypt("x") != encrypt("x")


def test_switch_database_follows_config(monkeypatch) -> None:
    """配置切库 → 执行库跟着切，旧登记降级 stale，且绝不复用旧库画像。"""
    dispose_all()
    monkeypatch.setattr(settings, "mysql_database", "shop_db")
    try:
        check = assert_ready()
        assert check.identity.endswith("/shop_db")

        with system_session() as s:
            status = {r.db_identity: r.status for r in s.query(ProfSource).all()}
        active = [k for k, v in status.items() if v == "active"]
        assert active == ["mysql:127.0.0.1:3306/shop_db"], f"active 应唯一且为当前库：{status}"

        sid = latest_schema_id()
        if sid is not None:
            with system_session() as s:
                owner = s.execute(
                    select(ProfSource.db_identity)
                    .join(ProfSnapshot, ProfSnapshot.source_id == ProfSource.id)
                    .where(ProfSnapshot.id == sid)
                ).scalar_one()
            assert owner.endswith("/shop_db"), f"取到了别的库的画像快照：{owner}"
    finally:
        dispose_all()
        monkeypatch.undo()
        # 把 active 恢复成配置里的库，不给后续测试留脏数据
        from profile.source import ensure_source

        ensure_source()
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
