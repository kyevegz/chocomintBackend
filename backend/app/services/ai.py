"""Llamadas a la IA (Claude o Gemini) usando su API REST directamente con httpx."""

import base64
import json
import re
import time

import httpx
from fastapi import HTTPException

from ..config import get_settings

settings = get_settings()

PHOTO_PROMPT = """Eres nutriólogo. Analiza la foto de comida y estima su contenido nutricional.
Si en la foto se ve una etiqueta nutrimental o un producto empaquetado, usa los datos de la etiqueta
y llena kcal_per_100g. Usa porciones típicas de México si no hay referencia de tamaño.

Responde SOLO con un JSON válido, sin texto extra, con esta forma exacta:
{
  "name": "nombre corto del platillo en español",
  "ingredients": [{"name": "ingrediente", "grams": 0, "kcal": 0}],
  "total_grams": 0,
  "kcal": 0,
  "protein_g": 0,
  "carbs_g": 0,
  "fat_g": 0,
  "is_packaged": false,
  "kcal_per_100g": null,
  "confidence": "baja | media | alta",
  "notes": "supuestos que hiciste, en una oración"
}
Si la foto no muestra comida, responde {"error": "no parece comida"}."""

PLAN_PROMPT = """Eres nutriólogo. Este PDF es un plan de alimentación semanal (tabla por días y tiempos
de comida). Conviértelo a JSON y ESTIMA las calorías de cada tiempo de comida con porciones típicas de México.

Reglas:
- day_index empieza en 0 para el PRIMER día que aparece en el plan (sea el día que sea) y sigue en orden.
- meal_type debe ser uno de: "desayuno", "comida", "snack", "cena".
- Copia la descripción del plan completa y legible (corrige los saltos de línea raros).
- Si dice "Libre", pon is_free = true y kcal = 0.
- Si da un rango (p. ej. "2 a 3 tacos", "6 a 8 nuggets") calcula con el punto medio.
- Lo que dice "puedes agregar ..." es opcional: NO lo sumes a las kcal, pero menciónalo en la descripción.
- "Si es necesario agrega unas gotas de aceite" cuenta como ~1 cucharadita.
- ingredients: máximo 4 ingredientes principales de lo que SÍ contaste, con gramos y kcal aproximados.
- Indicaciones generales (hidratación, alimentos libres) van en "notes".

Responde SOLO con un JSON válido, sin texto extra:
{
  "name": "nombre corto del plan",
  "first_day_name": "nombre del primer día, p. ej. Miércoles",
  "days": [
    {"day_index": 0, "day_name": "Miércoles", "meals": [
      {"meal_type": "desayuno", "description": "...", "kcal": 0, "is_free": false,
       "ingredients": [{"name": "...", "grams": 0, "kcal": 0}]}
    ]}
  ],
  "notes": "..."
}"""


def _num(v) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"\d+(?:[.,]\d+)?", v)
        return float(m.group().replace(",", ".")) if m else None
    return None


def clean_ingredients(items) -> list[dict]:
    """La IA a veces manda números como texto ("~100 g"). Los dejamos limpios."""
    out = []
    for i in items or []:
        if isinstance(i, dict) and i.get("name"):
            out.append({"name": str(i["name"])[:120], "grams": _num(i.get("grams")), "kcal": _num(i.get("kcal"))})
    return out


def _extract_json(text: str) -> dict:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise HTTPException(502, "La IA no devolvió un JSON válido")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        raise HTTPException(502, "La IA no devolvió un JSON válido")


def _call_claude(data: bytes, mime: str, prompt: str, max_tokens: int, timeout: float) -> str:
    if not settings.anthropic_api_key:
        raise HTTPException(500, "Falta ANTHROPIC_API_KEY en el servidor")
    b64 = base64.standard_b64encode(data).decode()
    block_type = "document" if mime == "application/pdf" else "image"
    body = {
        "model": settings.claude_model,
        "max_tokens": max_tokens,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": block_type, "source": {"type": "base64", "media_type": mime, "data": b64}},
                    {"type": "text", "text": prompt},
                ],
            }
        ],
    }
    try:
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": settings.anthropic_api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=body,
            timeout=timeout,
        )
    except httpx.TimeoutException:
        raise HTTPException(504, "La IA tardó demasiado, intenta de nuevo")
    if r.status_code != 200:
        raise HTTPException(502, f"Error de Claude ({r.status_code}): {r.text[:300]}")
    return "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")


# Errores temporales de Google (saturado, límite por minuto): vale la pena reintentar
RETRY_CODES = {429, 500, 503}


class _GeminiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _call_gemini(data: bytes, mime: str, prompt: str, max_tokens: int, timeout: float) -> str:
    """Prueba el modelo principal y, si está saturado o tarda demasiado, el de respaldo.
    Todo cabe dentro del tiempo que espera la app (no se reintenta un modelo que ya tardó)."""
    if not settings.gemini_api_key:
        raise HTTPException(500, "Falta GEMINI_API_KEY en el servidor")
    models = [settings.gemini_model]
    if settings.gemini_fallback_model and settings.gemini_fallback_model != settings.gemini_model:
        models.append(settings.gemini_fallback_model)

    last: _GeminiError | None = None
    for model in models:
        for attempt in range(2):
            try:
                return _gemini_once(model, data, mime, prompt, max_tokens, timeout)
            except _GeminiError as e:
                last = e
                if e.status == 504:  # tardó demasiado: pasar directo al de respaldo
                    break
                if e.status not in RETRY_CODES:
                    raise HTTPException(502, e.message)
                if attempt == 0:
                    time.sleep(2)
    if last and last.status == 504:
        raise HTTPException(504, "La IA tardó demasiado. Intenta de nuevo o con una foto/PDF más ligero.")
    raise HTTPException(503, "Gemini está saturado en este momento. Intenta de nuevo en un minuto.")


def _gemini_once(model: str, data: bytes, mime: str, prompt: str, max_tokens: int, timeout: float,
                 thinking: bool = True) -> str:
    config: dict = {"responseMimeType": "application/json", "maxOutputTokens": max_tokens}
    if thinking and settings.gemini_thinking:
        # Menos "razonamiento" = respuesta mucho más rápida (para esto no hace falta pensar tanto)
        config["thinkingConfig"] = {"thinkingLevel": settings.gemini_thinking}
    body = {
        "contents": [
            {
                "parts": [
                    {"inline_data": {"mime_type": mime, "data": base64.standard_b64encode(data).decode()}},
                    {"text": prompt},
                ]
            }
        ],
        "generationConfig": config,
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    try:
        r = httpx.post(url, headers={"x-goog-api-key": settings.gemini_api_key}, json=body, timeout=timeout)
    except httpx.TimeoutException:
        raise _GeminiError(504, f"Gemini ({model}) tardó más de {int(timeout)} s")
    except httpx.HTTPError:
        raise _GeminiError(503, f"No se pudo conectar con Gemini ({model})")
    if r.status_code == 400 and thinking and "thinking" in r.text.lower():
        # Algún modelo no acepta thinkingLevel: lo intentamos sin él
        return _gemini_once(model, data, mime, prompt, max_tokens, timeout, thinking=False)
    if r.status_code != 200:
        raise _GeminiError(r.status_code, f"Error de Gemini ({r.status_code}, modelo {model}): {r.text[:300]}")
    try:
        parts = r.json()["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError):
        raise _GeminiError(502, "Gemini no devolvió respuesta")
    # Solo el texto final (sin las partes de "pensamiento")
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def _ask(data: bytes, mime: str, prompt: str, max_tokens: int, provider: str | None, timeout: float) -> dict:
    provider = (provider or settings.ai_provider).lower()
    if provider == "gemini":
        text = _call_gemini(data, mime, prompt, max_tokens, timeout)
    else:
        text = _call_claude(data, mime, prompt, max_tokens, timeout)
    return _extract_json(text)


def analyze_food_photo(image: bytes, mime: str, provider: str | None = None) -> dict:
    result = _ask(image, mime, PHOTO_PROMPT, 8192, provider, timeout=settings.ai_photo_timeout)
    if "error" in result:
        raise HTTPException(422, result["error"])
    return result


def parse_meal_plan_pdf(pdf: bytes, provider: str | None = None) -> dict:
    return _ask(pdf, "application/pdf", PLAN_PROMPT, 32768, provider, timeout=settings.ai_pdf_timeout)


def quick_json(prompt: str, timeout: float = 12) -> dict | None:
    """Pregunta corta de solo texto (p. ej. traducir). Usa el modelo rápido.
    Si algo falla devuelve None: quien la llama sigue sin traducción."""
    try:
        if settings.gemini_api_key:
            config: dict = {"responseMimeType": "application/json", "maxOutputTokens": 2048}
            if settings.gemini_thinking:
                config["thinkingConfig"] = {"thinkingLevel": settings.gemini_thinking}
            model = settings.gemini_fallback_model or settings.gemini_model
            r = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": settings.gemini_api_key},
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": config},
                timeout=timeout,
            )
            if r.status_code != 200:
                return None
            parts = r.json()["candidates"][0]["content"]["parts"]
            return _extract_json("".join(p.get("text", "") for p in parts if not p.get("thought")))
        if settings.anthropic_api_key:
            r = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01"},
                json={"model": settings.claude_model, "max_tokens": 1024,
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=timeout,
            )
            if r.status_code != 200:
                return None
            return _extract_json("".join(b.get("text", "") for b in r.json().get("content", [])))
    except Exception:
        return None
    return None