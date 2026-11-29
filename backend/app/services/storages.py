"""Sube y borra fotos en Cloudinary usando su API REST (sin SDK)."""

import hashlib
import time
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException

from ..config import get_settings

settings = get_settings()
FOLDER = "chocomint"


def _credentials() -> tuple[str, str, str]:
    """Lee CLOUDINARY_URL (cloudinary://API_KEY:API_SECRET@CLOUD_NAME) o las 3 variables sueltas."""
    if settings.cloudinary_url:
        u = urlparse(settings.cloudinary_url)
        if u.scheme == "cloudinary" and u.username and u.password and u.hostname:
            return u.hostname, u.username, u.password
    if settings.cloudinary_cloud_name and settings.cloudinary_api_key and settings.cloudinary_api_secret:
        return settings.cloudinary_cloud_name, settings.cloudinary_api_key, settings.cloudinary_api_secret
    raise HTTPException(500, "Falta configurar Cloudinary (CLOUDINARY_URL) en el servidor")


def _sign(params: dict, secret: str) -> str:
    # Cloudinary firma los parámetros ordenados alfabéticamente + el secreto, con SHA-1
    to_sign = "&".join(f"{k}={params[k]}" for k in sorted(params))
    return hashlib.sha1((to_sign + secret).encode()).hexdigest()


def upload_image(data: bytes, mime: str, user_id: int) -> tuple[str, str]:
    """Sube la imagen y devuelve (url_https, public_id)."""
    cloud, key, secret = _credentials()
    params = {"folder": f"{FOLDER}/user_{user_id}", "timestamp": int(time.time())}
    form = {**{k: str(v) for k, v in params.items()}, "api_key": key, "signature": _sign(params, secret)}
    try:
        r = httpx.post(
            f"https://api.cloudinary.com/v1_1/{cloud}/image/upload",
            data=form,
            files={"file": ("foto", data, mime)},
            timeout=60,
        )
    except httpx.HTTPError:
        raise HTTPException(502, "No se pudo conectar con Cloudinary")
    if r.status_code != 200:
        raise HTTPException(502, f"Error de Cloudinary ({r.status_code}): {r.text[:200]}")
    body = r.json()
    return body["secure_url"], body["public_id"]


def delete_image(public_id: str) -> None:
    """Borra la imagen en Cloudinary. Si falla no detiene nada (solo queda la imagen huérfana)."""
    try:
        cloud, key, secret = _credentials()
        params = {"public_id": public_id, "timestamp": int(time.time())}
        form = {**{k: str(v) for k, v in params.items()}, "api_key": key, "signature": _sign(params, secret)}
        httpx.post(f"https://api.cloudinary.com/v1_1/{cloud}/image/destroy", data=form, timeout=30)
    except Exception:
        pass