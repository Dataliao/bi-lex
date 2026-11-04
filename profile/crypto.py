"""连接串的落库加密。

为什么必须加密：`data_source.uri_secret` 是要进仓库的**表数据**（不是 `.env`），
一旦明文，等于把业务库口令写进导出文件、备份、以及未来的截图里。

用 Fernet（AES-128-CBC + HMAC）。密钥来自 `SECRET_KEY`：
- 配了 → 稳定密钥，跨重启可解；
- 没配 → 进程内随机，重启后解旧密文会**明确报错**（不是静默解出乱码）。
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from config.settings import ConfigError, settings

_ENV_RANDOM_KEY: bytes | None = None


def _fernet() -> Fernet:
    raw = settings.secret_key.get_secret_value()
    if not raw:
        global _ENV_RANDOM_KEY
        if _ENV_RANDOM_KEY is None:
            # 没有显式密钥时仍然加密（至少不落明文），但代价是重启不可解 —— 会在解密时报错说明
            from cryptography.fernet import Fernet as _F

            _ENV_RANDOM_KEY = _F.generate_key()
        return Fernet(_ENV_RANDOM_KEY)
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ConfigError(
            "data_source 连接串解密失败：SECRET_KEY 与写入时不一致（或未配置）。"
            "配置固定 SECRET_KEY 后重新采集一次即可。"
        ) from exc
