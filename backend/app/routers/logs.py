from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Food, FoodLog, Photo, User
from ..schemas import DiaryDay, FoodLogIn, FoodLogOut
from ..security import get_current_user
from ..services.storage import delete_image

router = APIRouter(prefix="/logs", tags=["diario de comidas"])

MEAL_ORDER = {"desayuno": 0, "comida": 1, "snack": 2, "cena": 3, "otro": 4}


def to_out(log: FoodLog) -> FoodLogOut:
    data = {c: getattr(log, c) for c in FoodLogOut.model_fields if c != "has_photo"}
    data["ingredients"] = log.ingredients or []
    data["has_photo"] = log.photo_id is not None
    return FoodLogOut(**data)


def _own(db: Session, user: User, log_id: int) -> FoodLog:
    log = db.get(FoodLog, log_id)
    if log is None or log.user_id != user.id:
        raise HTTPException(404, "Registro no encontrado")
    return log


def _apply(db: Session, user: User, log: FoodLog, data: FoodLogIn) -> None:
    if data.photo_id is not None:
        photo = db.get(Photo, data.photo_id)
        if photo is None or photo.user_id != user.id:
            raise HTTPException(400, "Foto inválida")
    kcal = data.kcal
    if kcal is None:
        if data.kcal_per_100g is not None and data.grams is not None:
            kcal = data.kcal_per_100g * data.grams / 100
        else:
            raise HTTPException(422, "Indica las kcal, o las kcal por 100 g y los gramos")
    fields = data.model_dump(exclude={"save_to_catalog", "kcal", "ingredients"})
    for k, v in fields.items():
        setattr(log, k, v)
    log.kcal = round(kcal, 1)
    log.ingredients = [i.model_dump() for i in data.ingredients]

    if data.save_to_catalog and data.kcal_per_100g is not None and data.food_id is None:
        food = Food(user_id=user.id, name=data.name, kcal_per_100g=data.kcal_per_100g, default_grams=data.grams)
        if data.grams:
            per = 100 / data.grams
            food.protein_per_100g = round(data.protein_g * per, 1) if data.protein_g is not None else None
            food.carbs_per_100g = round(data.carbs_g * per, 1) if data.carbs_g is not None else None
            food.fat_per_100g = round(data.fat_g * per, 1) if data.fat_g is not None else None
        db.add(food)
        db.flush()
        log.food_id = food.id


@router.get("", response_model=list[FoodLogOut])
def list_logs(day: date, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    logs = db.scalars(select(FoodLog).where(FoodLog.user_id == user.id, FoodLog.log_date == day)).all()
    logs = sorted(logs, key=lambda l: (MEAL_ORDER.get(l.meal_type, 9), l.log_time or l.created_at.time(), l.id))
    return [to_out(l) for l in logs]


@router.get("/diary", response_model=list[DiaryDay])
def diary(start: date | None = None, end: date | None = None, only_photos: bool = False,
          db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Diario agrupado por día (por defecto los últimos 30 días, del más reciente al más antiguo)."""
    end = end or date.today()
    start = start or end - timedelta(days=29)
    stmt = select(FoodLog).where(FoodLog.user_id == user.id, FoodLog.log_date >= start, FoodLog.log_date <= end)
    if only_photos:
        stmt = stmt.where(FoodLog.photo_id.is_not(None))
    groups: dict[date, list[FoodLog]] = defaultdict(list)
    for l in db.scalars(stmt).all():
        groups[l.log_date].append(l)
    result = []
    for d in sorted(groups, reverse=True):
        entries = sorted(groups[d], key=lambda l: (MEAL_ORDER.get(l.meal_type, 9), l.id))
        result.append(DiaryDay(date=d, total_kcal=round(sum(e.kcal for e in entries), 1),
                               entries=[to_out(e) for e in entries]))
    return result


@router.get("/{log_id}", response_model=FoodLogOut)
def get_log(log_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return to_out(_own(db, user, log_id))


@router.post("", response_model=FoodLogOut, status_code=201)
def create_log(data: FoodLogIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    log = FoodLog(user_id=user.id)
    _apply(db, user, log, data)
    db.add(log)
    db.commit()
    return to_out(log)


@router.put("/{log_id}", response_model=FoodLogOut)
def update_log(log_id: int, data: FoodLogIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    log = _own(db, user, log_id)
    _apply(db, user, log, data)
    db.commit()
    return to_out(log)


@router.delete("/{log_id}", status_code=204)
def delete_log(log_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    log = _own(db, user, log_id)
    photo = db.get(Photo, log.photo_id) if log.photo_id else None
    db.delete(log)
    if photo is not None:  # también se borra la foto (de Neon y de Cloudinary)
        if photo.public_id:
            delete_image(photo.public_id)
        db.delete(photo)
    db.commit()
    return Response(status_code=204)