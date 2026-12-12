"""Single local profile API; only explicitly confirmed fields are stored here."""

from fastapi import APIRouter, Depends, HTTPException, Response

from app.core.database import SQLiteStore
from app.schemas.profile import ProfileConfirmRequest, ProfileResponse

router = APIRouter(prefix="/profile", tags=["profile"])


async def get_store() -> SQLiteStore:
    return SQLiteStore()


@router.get("")
async def read_profile(store: SQLiteStore = Depends(get_store)) -> ProfileResponse:
    return store.get_profile()


@router.post("/confirm")
async def confirm_profile(
    request: ProfileConfirmRequest, store: SQLiteStore = Depends(get_store)
) -> ProfileResponse:
    try:
        profile = store.confirm_profile(request.document_ids)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Document not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Confirm at least one field before confirming the profile") from exc
    return profile


@router.delete("", status_code=204)
async def delete_profile(store: SQLiteStore = Depends(get_store)) -> Response:
    store.delete_profile()
    return Response(status_code=204)
