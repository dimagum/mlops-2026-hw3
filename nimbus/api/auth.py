import json
import os
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException

_STATE_PATH = Path(__file__).resolve().parents[2] / "data" / "service_state.json"
_IDENTITIES = {
    u["user_id"]: u
    for u in json.loads(_STATE_PATH.read_text(encoding="utf-8"))["identities"]
}
_TOKENS = {}
for _user_id in _IDENTITIES:
    _token = os.environ.get(f"TOKEN_{_user_id.upper()}")
    if _token:
        _TOKENS[_token] = _user_id


@dataclass(frozen=True)
class Identity:
    user_id: str
    tenant_id: str
    role: str


def identity_from_token(token: str) -> Identity:
    """Определяет пользователя и организацию по непрозрачному токену."""
    user_id = _TOKENS.get(token)
    if user_id is None:
        raise HTTPException(status_code=401, detail="unknown token")
    u = _IDENTITIES[user_id]
    return Identity(user_id=user_id, tenant_id=u["tenant_id"], role=u["role"])
