from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..database import get_db
from ..models import Food, User
from ..schemas import FoodIn, FoodOut, FoodResult
from ..security import get_current_user
from ..services.foodsearch import off_barcode, search_online

router = APIRouter(prefix="/foods", tags=["catálogo de alimentos"])


def _own(db: Session, user: User, food_id: int) -> Food:
    food = db.get(Food, food_id)
    if food is None or food.user_id != user.id:
        raise HTTPException(404, "Alimento no encontrado")
    return food


def _mine(f: Food) -> FoodResult:
    return FoodResult(
        id=f.id, source="mine", external_id=f.external_id, barcode=f.barcode, name=f.name, brand=f.brand,
        kcal_per_100g=f.kcal_per_100g, protein_per_100g=f.protein_per_100g, carbs_per_100g=f.carbs_per_100g,
        fat_per_100g=f.fat_per_100g, default_grams=f.default_grams,
    )


@router.get("", response_model=list[FoodOut])
def list_foods(q: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(Food).where(Food.user_id == user.id)
    if q:
        stmt = stmt.where(or_(Food.name.ilike(f"%{q}%"), Food.brand.ilike(f"%{q}%")))
    return db.scalars(stmt.order_by(Food.name).limit(100)).all()


@router.get("/search", response_model=list[FoodResult])
async def search_foods(q: str, online: bool = True, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    """Busca primero en tus productos y luego en Open Food Facts (México) y USDA."""
    q = q.strip()
    if len(q) < 2:
        return []
    mine = db.scalars(
        select(Food).where(Food.user_id == user.id, or_(Food.name.ilike(f"%{q}%"), Food.brand.ilike(f"%{q}%")))
        .order_by(Food.name).limit(15)
    ).all()
    results = [_mine(f) for f in mine]
    if online:
        off, usda = await run_in_threadpool(search_online, q)
        known = {(f.source, f.external_id) for f in mine}
        for r in off + usda:
            if (r["source"], r["external_id"]) not in known:  # no repetir lo que ya guardaste
                results.append(FoodResult(**r))
    return results


@router.get("/barcode/{code}", response_model=FoodResult)
async def by_barcode(code: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Código de barras: primero en tus productos, si no en Open Food Facts."""
    code = "".join(c for c in code if c.isdigit())
    if not 6 <= len(code) <= 14:
        raise HTTPException(422, "Código de barras inválido")
    mine = db.scalar(select(Food).where(Food.user_id == user.id, Food.barcode == code))
    if mine:
        return _mine(mine)
    found = await run_in_threadpool(off_barcode, code)
    if found is None:
        raise HTTPException(404, "No encontramos ese producto. Tómale foto a la etiqueta y la IA lo lee.")
    return FoodResult(**found)


@router.post("", response_model=FoodOut, status_code=201)
def create_food(data: FoodIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Guarda en tu catálogo. Si ya tenías ese producto (mismo código o mismo origen), lo actualiza."""
    existing = None
    if data.barcode:
        existing = db.scalar(select(Food).where(Food.user_id == user.id, Food.barcode == data.barcode))
    if existing is None and data.external_id and data.source in ("off", "usda"):
        existing = db.scalar(select(Food).where(
            Food.user_id == user.id, Food.source == data.source, Food.external_id == data.external_id))
    food = existing or Food(user_id=user.id)
    for k, v in data.model_dump().items():
        setattr(food, k, v)
    if existing is None:
        db.add(food)
    db.commit()
    return food


@router.put("/{food_id}", response_model=FoodOut)
def update_food(food_id: int, data: FoodIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    food = _own(db, user, food_id)
    for k, v in data.model_dump().items():
        setattr(food, k, v)
    db.commit()
    return food


@router.delete("/{food_id}", status_code=204)
def delete_food(food_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.delete(_own(db, user, food_id))
    db.commit()
    return Response(status_code=204)