"""Agua, peso/medidas, pasos y resúmenes."""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import BodyLog, StepLog, User, WaterLog
from ..schemas import (
    BodyIn, BodyOut, DaySummary, StepsIn, StepsOut, WaterDay, WaterIn, WaterOut, WeekSummary,
)
from ..security import get_current_user
from ..services.calc import DEFICIT_DISCLAIMER
from ..services.energy import day_summary, get_profile, steps_estimate

router = APIRouter()


# ---------------- Agua ----------------
@router.get("/water", response_model=WaterDay, tags=["agua"])
def water_day(day: date, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    entries = db.scalars(select(WaterLog).where(WaterLog.user_id == user.id, WaterLog.log_date == day)
                         .order_by(WaterLog.id)).all()
    return WaterDay(date=day, total_ml=sum(e.ml for e in entries), goal_ml=get_profile(db, user).water_goal_ml,
                    entries=[WaterOut.model_validate(e) for e in entries])


@router.post("/water", response_model=WaterOut, status_code=201, tags=["agua"])
def add_water(data: WaterIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    w = WaterLog(user_id=user.id, **data.model_dump())
    db.add(w)
    db.commit()
    return w


@router.delete("/water/{water_id}", status_code=204, tags=["agua"])
def delete_water(water_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    w = db.get(WaterLog, water_id)
    if w is None or w.user_id != user.id:
        raise HTTPException(404, "Registro no encontrado")
    db.delete(w)
    db.commit()
    return Response(status_code=204)


# ---------------- Peso y medidas ----------------
@router.get("/body", response_model=list[BodyOut], tags=["peso y medidas"])
def list_body(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.scalars(select(BodyLog).where(BodyLog.user_id == user.id)
                      .order_by(BodyLog.log_date, BodyLog.id)).all()


@router.post("/body", response_model=BodyOut, status_code=201, tags=["peso y medidas"])
def add_body(data: BodyIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Un registro por día: si ese día ya tiene uno, se actualizan los campos que mandes."""
    b = db.scalar(select(BodyLog).where(BodyLog.user_id == user.id, BodyLog.log_date == data.log_date))
    if b is None:
        b = BodyLog(user_id=user.id, **data.model_dump())
        db.add(b)
    else:
        for k, v in data.model_dump(exclude={"log_date"}).items():
            if v is not None:
                setattr(b, k, v)
    db.commit()
    return b


@router.delete("/body/{body_id}", status_code=204, tags=["peso y medidas"])
def delete_body(body_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    b = db.get(BodyLog, body_id)
    if b is None or b.user_id != user.id:
        raise HTTPException(404, "Registro no encontrado")
    db.delete(b)
    db.commit()
    return Response(status_code=204)


# ---------------- Pasos ----------------
def _steps_out(db: Session, user: User, day: date, log: StepLog | None) -> StepsOut:
    steps = log.steps if log else 0
    return StepsOut(date=day, steps=steps, source=log.source if log else "manual",
                    goal=get_profile(db, user).step_goal, **steps_estimate(db, user, steps, day))


@router.get("/steps", response_model=StepsOut, tags=["pasos"])
def get_steps(day: date, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    log = db.scalar(select(StepLog).where(StepLog.user_id == user.id, StepLog.log_date == day))
    return _steps_out(db, user, day, log)


@router.put("/steps/{day}", response_model=StepsOut, tags=["pasos"])
def set_steps(day: date, data: StepsIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Guarda los pasos del día (reemplaza el valor anterior). La app lo llama con el sensor o a mano."""
    log = db.scalar(select(StepLog).where(StepLog.user_id == user.id, StepLog.log_date == day))
    if log is None:
        log = StepLog(user_id=user.id, log_date=day)
        db.add(log)
    log.steps = data.steps
    log.source = data.source
    db.commit()
    return _steps_out(db, user, day, log)


# ---------------- Resúmenes ----------------
@router.get("/summary/day", response_model=DaySummary, tags=["resumen"])
def summary_day(day: date, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return day_summary(db, user, day)


@router.get("/summary/week", response_model=WeekSummary, tags=["resumen"])
def summary_week(start: date, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    days = [day_summary(db, user, start + timedelta(days=i)) for i in range(7)]
    today = date.today()
    past = [d for d in days if d["date"] <= today]
    consumed = sum(d["consumed_kcal"] for d in past)
    known = all(d["expenditure_kcal"] is not None for d in past) and past
    exp = sum(d["expenditure_kcal"] for d in past) if known else None
    deficit = round(exp - consumed, 1) if known else None
    return WeekSummary(
        start_date=start, days=days, consumed_kcal=round(consumed, 1),
        expenditure_kcal=round(exp, 1) if exp is not None else None, deficit_kcal=deficit,
        estimated_fat_kg=round(deficit / 7700, 2) if deficit is not None else None,
        disclaimer=DEFICIT_DISCLAIMER + " Solo cuenta días hasta hoy. 7700 kcal ≈ 1 kg es una aproximación.",
    )
