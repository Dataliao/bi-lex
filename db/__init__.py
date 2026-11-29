"""db 包：声明基类、9 张系统表模型、引擎与会话。"""

from db.base import Base, TimestampMixin
from db.models import ALL_TABLES as _ALL_TABLES  # noqa: F401  触发模型注册

__all__ = ["Base", "TimestampMixin", "ALL_TABLES"]

ALL_TABLES = _ALL_TABLES
