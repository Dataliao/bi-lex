"""分层守卫（S1 验收④）。

守五件事，全部是静态扫描，不依赖运行时行为：
1. `engine/` 不得 import `lexicon.repository` —— 生成层不许直连词典存储，只能吃渲染好的上下文。
2. `profile/` 不得 import `engine/` —— 画像不知道有生成器这回事。
3. `engine/` 里不许拼 SQL 字符串 —— SQL 只能来自模板/白名单组装，拼接是注入与幻觉的共同入口。
4. `api/routers/` 只调 `api.services`，不直接碰 db/profile/lexicon/engine。
5. `api/main.py` 不写业务也不写路由：只准装配（api / config / telemetry / 框架自身）。

这些规则的价值在于：它们挡的不是"写错"，而是"写着写着就绕过去了"。
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

RUNTIME_PACKAGES = ["config", "llm", "db", "profile", "lexicon", "engine", "api", "telemetry", "tools"]

# 路由层允许出现的**非框架**导入前缀：协议模型 + 服务层。
ROUTER_ALLOWED = ("api", "config", "telemetry", "fastapi", "starlette")

# `api/main.py` 允许出现的导入前缀：装配所需的最小集合。
COMPOSITION_ALLOWED = ("api", "config", "telemetry", "fastapi", "starlette")


def _py_files(pkg: str) -> list[Path]:
    base = ROOT / pkg
    if not base.exists():
        return []
    return [p for p in base.rglob("*.py") if "__pycache__" not in p.parts]


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


@pytest.mark.parametrize("path", _py_files("engine"))
def test_engine_must_not_import_lexicon_repository(path: Path) -> None:
    for mod in _imports(path):
        assert not mod.startswith("lexicon.repository"), (
            f"{path.relative_to(ROOT)} 直接 import 了 {mod}；"
            "生成层只允许消费 DictionaryContext，不允许自己查词典"
        )


@pytest.mark.parametrize("path", _py_files("profile"))
def test_profile_must_not_import_engine(path: Path) -> None:
    for mod in _imports(path):
        assert not mod.startswith("engine"), (
            f"{path.relative_to(ROOT)} import 了 {mod}；画像层不得依赖生成层"
        )


_SQL_CONCAT = re.compile(
    r"""(?ix)
    ( f["']\s*(select|insert|update|delete)\b )           # f 字符串以 SQL 关键字开头
    | ( ["']\s*\b(select|insert|update|delete)\b[^"']*["']\s*\+ )  # "SELECT ..." + x
    | ( \+\s*["']\s*\b(select|insert|update|delete)\b )   # x + "SELECT ..."
    """,
)


@pytest.mark.parametrize("path", _py_files("engine"))
def test_engine_must_not_concat_sql(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    hits = [m.group(0).strip() for m in _SQL_CONCAT.finditer(source)]
    assert not hits, (
        f"{path.relative_to(ROOT)} 出现 SQL 字符串拼接：{hits[:3]}；"
        "SQL 必须由模板与白名单组装（计划 §2.4 风险 R6）"
    )


@pytest.mark.parametrize("path", _py_files("api/routers"))
def test_routers_only_talk_to_services(path: Path) -> None:
    """路由层只做协议转换：碰数据库、碰引擎都算越界，取数一律走 api/services。"""
    if path.name == "__init__.py":
        return
    for mod in _imports(path):
        if mod == "__future__" or mod.split(".")[0] in sys.stdlib_module_names:
            continue
        assert mod.startswith(ROUTER_ALLOWED), (
            f"{path.relative_to(ROOT)} 直接 import 了 {mod}；"
            "路由层只做协议转换，取数走 api/services/*.py"
        )


def test_api_main_is_assembly_only() -> None:
    """装配文件里出现路由装饰器就说明路由开始往入口堆了，一律不允许。

    用 AST 判装饰器而不是正则扫文本：文档里会提到 `@app.get` 这个词，
    正则会把注释也当成代码，测出来的"违规"其实是自己写的说明。
    """
    path = ROOT / "api" / "main.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders = [
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        for deco in node.decorator_list
        if "app." in ast.unparse(deco)
    ]
    assert not offenders, (
        f"api/main.py 里出现了路由定义 {offenders}；"
        "请放到 api/routers/ 下并在 api/routers/__init__.py 登记"
    )
    for mod in _imports(path):
        if mod.split(".")[0] in sys.stdlib_module_names or mod == "__future__":
            continue
        assert mod.startswith(COMPOSITION_ALLOWED), (
            f"api/main.py 直接 import 了 {mod}；入口只做装配，取数走 api/services/"
        )


def test_all_runtime_packages_importable() -> None:
    """包能 import 说明没有明显的循环依赖与语法错误。"""
    import importlib

    for pkg in RUNTIME_PACKAGES:
        importlib.import_module(pkg)
