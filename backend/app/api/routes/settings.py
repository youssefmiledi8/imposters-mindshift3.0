from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.errors import AppError, NotFoundError
from app.core.rate_limit import rate_limit_default
from app.db.session import get_db
from app.models import User
from app.schemas import ApiKeyIn, PreferencesPatch, Provider
from app.services import settings_service
from app.services.catalog import CATALOG, PRICING_AS_OF
from app.services.eco_service import EcoCoefficients
from app.services.llm_service import get_provider

router = APIRouter(tags=["settings"], dependencies=[Depends(rate_limit_default)])


@router.get("/settings")
def get_settings_(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {"preferences": settings_service.get_preferences(db, user),
            "providers": settings_service.provider_status(db, user),
            "eco_defaults": EcoCoefficients().as_dict(), "pricing_as_of": PRICING_AS_OF}


@router.patch("/settings")
def patch_settings(body: PreferencesPatch, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    patch = body.model_dump(exclude_unset=True)
    if "eco" in patch:
        valid = set(EcoCoefficients().as_dict())
        unknown = set(patch["eco"]) - valid
        if unknown:
            raise AppError(f"Unknown eco coefficient(s): {', '.join(sorted(unknown))}", code="validation_error",
                           status_code=422)
        if any(isinstance(v, (int, float)) and not isinstance(v, bool) and v < 0 for v in patch["eco"].values()):
            raise AppError("Eco coefficients must be non-negative", code="validation_error", status_code=422)
    return {"preferences": settings_service.update_preferences(db, user, patch)}


@router.put("/settings/api-keys/{provider}")
def put_api_key(provider: Provider, body: ApiKeyIn, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    cred = settings_service.set_api_key(db, user, provider, body.api_key)
    # The key itself is never echoed back - only a masked hint.
    return {"provider": provider, "configured": True, "key_hint": cred.key_hint}


@router.delete("/settings/api-keys/{provider}", status_code=204)
def delete_api_key(provider: Provider, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not settings_service.delete_api_key(db, user, provider):
        raise NotFoundError("No stored key for this provider")
    return Response(status_code=204)


@router.get("/providers")
def providers(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {"providers": settings_service.provider_status(db, user), "pricing_as_of": PRICING_AS_OF}


@router.get("/providers/{provider}/models")
async def provider_models(provider: Provider, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Live model list from the provider API (also validates the key); falls back to the catalog."""
    key = settings_service.resolve_api_key(db, user, provider)
    catalog = list(CATALOG[provider]["models"].keys())
    if not key:
        return {"provider": provider, "source": "catalog", "models": catalog, "key_valid": None}
    try:
        live = await get_provider(provider, key).list_models()
        return {"provider": provider, "source": "provider_api", "models": live, "key_valid": True}
    except Exception as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        return {"provider": provider, "source": "catalog", "models": catalog,
                "key_valid": False if status in (400, 401, 403) else None,
                "error": f"Could not list models ({status or type(exc).__name__})"}
