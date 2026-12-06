"""User preferences and provider credential resolution."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.models import ProviderCredential, User, UserSettings
from app.services.catalog import CATALOG, PROVIDERS
from app.services.eco_service import EcoCoefficients

DEFAULT_PREFERENCES: dict = {
    "default_provider": "gemini",
    "default_models": {p: CATALOG[p]["default_model"] for p in PROVIDERS},
    "default_rate": 0.5,
    "default_temperature": 0.2,
    "default_max_output_tokens": 1024,
    "default_eval_mode": "economy",
    "preserve_constraints": True,
    "preserve_entities": True,
    "remove_fillers": True,
    "use_provider_token_count": True,
    "judge_provider": None,   # None -> same provider as the run
    "judge_model": None,      # None -> same model as the run
    "eco": EcoCoefficients().as_dict(),
    "pricing_overrides": {},  # {"groq/llama-3.3-70b-versatile": {"input": 0.59, "output": 0.79}}
}


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def get_preferences(db: Session, user: User) -> dict:
    row = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    return _merge(DEFAULT_PREFERENCES, row.preferences if row else {})


def update_preferences(db: Session, user: User, patch: dict) -> dict:
    row = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    if row is None:
        row = UserSettings(user_id=user.id, preferences={})
        db.add(row)
    stored = _merge(row.preferences or {}, {k: v for k, v in patch.items() if k != "pricing_overrides"})
    if "pricing_overrides" in patch:  # replaced wholesale so overrides can be removed
        stored["pricing_overrides"] = patch["pricing_overrides"] or {}
    row.preferences = stored
    db.commit()
    return _merge(DEFAULT_PREFERENCES, row.preferences)


def set_api_key(db: Session, user: User, provider: str, api_key: str) -> ProviderCredential:
    cred = db.scalar(select(ProviderCredential).where(ProviderCredential.user_id == user.id,
                                                      ProviderCredential.provider == provider))
    if cred is None:
        cred = ProviderCredential(user_id=user.id, provider=provider)
        db.add(cred)
    cred.encrypted_key = encrypt_secret(api_key.strip())
    cred.key_hint = mask_secret(api_key.strip())
    db.commit()
    return cred


def delete_api_key(db: Session, user: User, provider: str) -> bool:
    cred = db.scalar(select(ProviderCredential).where(ProviderCredential.user_id == user.id,
                                                      ProviderCredential.provider == provider))
    if cred is None:
        return False
    db.delete(cred)
    db.commit()
    return True


def _server_key(provider: str) -> str:
    s = get_settings()
    return {"gemini": s.gemini_api_key, "groq": s.groq_api_key}.get(provider, "")


def resolve_api_key(db: Session, user: User, provider: str) -> str:
    """User key takes precedence over the server-level key. Returns '' when not configured."""
    cred = db.scalar(select(ProviderCredential).where(ProviderCredential.user_id == user.id,
                                                      ProviderCredential.provider == provider))
    if cred is not None:
        return decrypt_secret(cred.encrypted_key)
    return _server_key(provider)


def provider_status(db: Session, user: User) -> list[dict]:
    creds = {c.provider: c for c in db.scalars(select(ProviderCredential).where(
        ProviderCredential.user_id == user.id))}
    out = []
    for p in PROVIDERS:
        c = creds.get(p)
        source = "user" if c else ("server" if _server_key(p) else None)
        out.append({
            "provider": p, "label": CATALOG[p]["label"], "configured": source is not None, "key_source": source,
            "key_hint": c.key_hint if c else None, "default_model": CATALOG[p]["default_model"],
            "models": [{"id": m, **info} for m, info in CATALOG[p]["models"].items()],
        })
    return out
