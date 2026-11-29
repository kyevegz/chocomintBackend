from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Food, User
from ..schemas import FoodIn, FoodOut
from ..security import get_current_user

router = APIRouter(prefix="/foods", tags=["catálogo de alimentos"])


def _own(db: Session, user: User, food_id: int) -> Food:
    food = db.get(Food, food_id)
    if food is None or food.user_id != user.id:
        raise HTTPException(404, "Alimento no encontrado")
    return food


@router.get("", response_model=list[FoodOut])
def list_foods(q: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(Food).where(Food.user_id == user.id)
    if q:
        stmt = stmt.where(Food.name.ilike(f"%{q}%"))
    return db.scalars(stmt.order_by(Food.name).limit(100)).all()


@router.post("", response_model=FoodOut, status_code=201)
def create_food(data: FoodIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    food = Food(user_id=user.id, **data.model_dump())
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
