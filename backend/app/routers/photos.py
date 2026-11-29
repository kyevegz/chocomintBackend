from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import Photo, User
from ..security import get_current_user
from ..services.ai import _num, analyze_food_photo, clean_ingredients
from ..services.storage import upload_image
from ..schemas import PhotoAnalysisOut

settings = get_settings()
router = APIRouter(tags=["fotos e IA"])

ALLOWED = {"image/jpeg", "image/png", "image/webp"}


class PhotoOut(BaseModel):
    photo_id: int


async def _read(file: UploadFile) -> tuple[bytes, str]:
    mime = file.content_type or "image/jpeg"
    if mime not in ALLOWED:
        raise HTTPException(415, "Solo se aceptan fotos JPG, PNG o WEBP")
    data = await file.read()
    if len(data) > settings.max_photo_bytes:
        raise HTTPException(413, "La foto es muy grande (máx. 3 MB). La app la comprime antes de subirla.")
    return data, mime


def _store(data: bytes, mime: str, db: Session, user: User) -> Photo:
    """Sube la foto a Cloudinary y guarda en Neon solo su dirección."""
    url, public_id = upload_image(data, mime, user.id)
    photo = Photo(user_id=user.id, mime=mime, url=url, public_id=public_id)
    db.add(photo)
    db.commit()
    return photo


@router.post("/photos", response_model=PhotoOut, status_code=201)
async def upload_photo(file: UploadFile = File(...), db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    """Sube una foto sin analizarla (para registros manuales con foto)."""
    data, mime = await _read(file)
    photo = await run_in_threadpool(_store, data, mime, db, user)
    return PhotoOut(photo_id=photo.id)


@router.get("/photos/{photo_id}")
def get_photo(photo_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    photo = db.get(Photo, photo_id)
    if photo is None or photo.user_id != user.id:
        raise HTTPException(404, "Foto no encontrada")
    if photo.url:
        # La app sigue pidiendo /photos/{id}; aquí la mandamos a Cloudinary
        return RedirectResponse(photo.url, status_code=307, headers={"Cache-Control": "private, max-age=86400"})
    if photo.content:  # fotos viejas que se guardaron en Neon antes del cambio
        return Response(content=photo.content, media_type=photo.mime,
                        headers={"Cache-Control": "private, max-age=86400"})
    raise HTTPException(404, "Foto no encontrada")


@router.post("/ai/analyze-photo", response_model=PhotoAnalysisOut)
async def analyze_photo(file: UploadFile = File(...), provider: str | None = None,
                        db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Guarda la foto y le pide a la IA una estimación. NO crea el registro: la app muestra
    la propuesta para que la edites y luego la guarda con POST /logs."""
    data, mime = await _read(file)
    # primero la IA (si no es comida, no se sube nada). En otro hilo para no congelar el servidor
    r = await run_in_threadpool(analyze_food_photo, data, mime, provider)
    photo = await run_in_threadpool(_store, data, mime, db, user)

    def num(key):
        return _num(r.get(key))

    return PhotoAnalysisOut(
        photo_id=photo.id,
        name=str(r.get("name") or "Comida"),
        ingredients=clean_ingredients(r.get("ingredients")),
        total_grams=num("total_grams"),
        kcal=num("kcal") or 0.0,
        protein_g=num("protein_g"),
        carbs_g=num("carbs_g"),
        fat_g=num("fat_g"),
        is_packaged=bool(r.get("is_packaged")),
        kcal_per_100g=num("kcal_per_100g"),
        confidence=r.get("confidence"),
        notes=r.get("notes"),
    )