"""S1 验收②：缺 LLM key 时 /healthz 仍返回 200，并如实报告 llm_configured=false。

这条守卫的意义：健康检查本身不能依赖外部服务。
旧系统"缺配置就崩"会让本地起服务变成一场配置考古。
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import app
from config.settings import Settings, settings


def test_healthz_ok() -> None:
    with TestClient(app) as client:
        resp = client.get("/healthz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in {"ok", "degraded"}
    assert body["db"]["system"] == "ok"
    assert set(body) >= {"status", "version", "db", "db_identity", "llm_configured", "snapshot_id"}


def test_healthz_survives_missing_llm_key(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_api_key", type(settings.llm_api_key)(""))
    with TestClient(app) as client:
        resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["llm_configured"] is False


def test_settings_has_no_default_model() -> None:
    """模型名必须来自配置。默认值一多，"到底跑的哪个模型"就永远说不清了。"""
    assert Settings.model_fields["llm_model"].default == ""
    assert Settings.model_fields["embedding_model"].default == ""


def test_db_identity_never_leaks_password() -> None:
    s = Settings(mysql_password="super-secret", mysql_database="business_v2")
    assert "super-secret" not in s.db_identity()
    assert s.db_identity().startswith("mysql:")
