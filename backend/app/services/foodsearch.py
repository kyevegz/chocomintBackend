"""Búsqueda de alimentos en bases públicas.

- Open Food Facts: productos empaquetados y códigos de barras (sin API key).
- USDA FoodData Central: alimentos genéricos (pollo, arroz, manzana…), en inglés.
Todos los valores se normalizan a "por 100 g".
"""

import json
from concurrent.futures import ThreadPoolExecutor

import httpx

from ..config import get_settings
from .ai import quick_json

settings = get_settings()

OFF_FIELDS = "code,product_name,product_name_es,generic_name_es,brands,nutriments,serving_quantity"
USDA_ENERGY = {1008, 2047, 2048}  # kcal (Atwater general / específico)
USDA_PROTEIN, USDA_FAT, USDA_CARBS = 1003, 1004, 1005


def _headers() -> dict:
    # Open Food Facts pide identificar la app con un User-Agent propio
    return {"User-Agent": settings.off_user_agent}


def _f(v) -> float | None:
    try:
        return round(float(v), 2) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


# ---------------- Open Food Facts ----------------
def _off_to_result(p: dict) -> dict | None:
    n = p.get("nutriments") or {}
    kcal = _f(n.get("energy-kcal_100g"))
    if kcal is None and _f(n.get("energy_100g")) is not None:
        kcal = round(_f(n.get("energy_100g")) / 4.184, 1)  # viene en kJ
    name = (p.get("product_name_es") or p.get("product_name") or p.get("generic_name_es") or "").strip()
    if not name or kcal is None:
        return None
    brand = (p.get("brands") or "").split(",")[0].strip() or None
    serving = _f(p.get("serving_quantity"))
    return {
        "source": "off",
        "external_id": str(p.get("code") or ""),
        "barcode": str(p.get("code") or "") or None,
        "name": name[:200],
        "brand": brand[:120] if brand else None,
        "kcal_per_100g": kcal,
        "protein_per_100g": _f(n.get("proteins_100g")),
        "carbs_per_100g": _f(n.get("carbohydrates_100g")),
        "fat_per_100g": _f(n.get("fat_100g")),
        "default_grams": serving if serving and 0 < serving < 2000 else None,
    }


def off_barcode(code: str) -> dict | None:
    """Busca un código de barras. None si no existe o no tiene calorías."""
    try:
        r = httpx.get(
            f"https://world.openfoodfacts.org/api/v2/product/{code}.json",
            params={"fields": OFF_FIELDS, "lc": "es"},
            headers=_headers(), timeout=12,
        )
        if r.status_code != 200:
            return None
        body = r.json()
        if body.get("status") != 1:
            return None
        return _off_to_result(body.get("product") or {})
    except (httpx.HTTPError, ValueError):
        return None


def off_search(q: str, limit: int = 10) -> list[dict]:
    """Búsqueda por texto en productos vendidos en México (mx.openfoodfacts.org)."""
    try:
        r = httpx.get(
            "https://mx.openfoodfacts.org/cgi/search.pl",
            params={"search_terms": q, "search_simple": 1, "action": "process", "json": 1,
                    "page_size": limit, "fields": OFF_FIELDS, "lc": "es"},
            headers=_headers(), timeout=10,
        )
        if r.status_code != 200:
            return []
        out = [_off_to_result(p) for p in r.json().get("products", [])]
        return [x for x in out if x]
    except (httpx.HTTPError, ValueError):
        return []


# ---------------- USDA ----------------
def _usda_nutrient(food: dict, ids: set[int]) -> float | None:
    for n in food.get("foodNutrients", []):
        nid = n.get("nutrientId") or (n.get("nutrient") or {}).get("id")
        if nid in ids and n.get("value") is not None:
            return _f(n["value"])
    return None


def usda_search(q_en: str, limit: int = 8) -> list[dict]:
    if not settings.usda_api_key:
        return []
    try:
        r = httpx.post(
            "https://api.nal.usda.gov/fdc/v1/foods/search",
            params={"api_key": settings.usda_api_key},
            # Foundation y SR Legacy = alimentos genéricos con valores por 100 g
            json={"query": q_en, "dataType": ["Foundation", "SR Legacy"], "pageSize": limit},
            timeout=10,
        )
        if r.status_code != 200:
            return []
        out = []
        for food in r.json().get("foods", []):
            kcal = _usda_nutrient(food, USDA_ENERGY)
            if kcal is None:
                continue
            out.append({
                "source": "usda",
                "external_id": str(food.get("fdcId")),
                "barcode": None,
                "name": (food.get("description") or "")[:200],
                "brand": None,
                "kcal_per_100g": kcal,
                "protein_per_100g": _usda_nutrient(food, {USDA_PROTEIN}),
                "carbs_per_100g": _usda_nutrient(food, {USDA_CARBS}),
                "fat_per_100g": _usda_nutrient(food, {USDA_FAT}),
                "default_grams": None,
            })
        return out
    except (httpx.HTTPError, ValueError):
        return []


def usda_search_es(q: str) -> list[dict]:
    """Traduce la búsqueda al inglés, consulta USDA y traduce los nombres de vuelta al español."""
    t = quick_json(
        'Traduce al inglés este alimento para buscarlo en la base USDA FoodData Central. '
        f'Responde SOLO JSON {{"en": "..."}}. Alimento: {json.dumps(q, ensure_ascii=False)}'
    )
    q_en = (t or {}).get("en") or q
    results = usda_search(str(q_en))
    if not results:
        return []
    names = [r["name"] for r in results]
    tr = quick_json(
        "Traduce al español de México estos nombres de alimentos de la USDA. Hazlos cortos y claros, "
        'conserva el estado (crudo, cocido, asado…). Responde SOLO JSON {"names": [...]} en el mismo orden: '
        + json.dumps(names, ensure_ascii=False)
    )
    es = (tr or {}).get("names")
    if isinstance(es, list) and len(es) == len(results):
        for r, n in zip(results, es):
            if isinstance(n, str) and n.strip():
                r["name"] = n.strip()[:200]
    return results


def search_online(q: str) -> tuple[list[dict], list[dict]]:
    """Consulta Open Food Facts y USDA al mismo tiempo."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        off = pool.submit(off_search, q)
        usda = pool.submit(usda_search_es, q)
        return off.result(), usda.result()