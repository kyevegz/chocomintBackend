"""Funciones que combinan la base de datos con los cálculos."""

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import BodyLog, FoodLog, MealPlanItem, MealPlanWeek, Profile, StepLog, User, WaterLog
from .calc import DEFICIT_DISCLAIMER, daily_expenditure, steps_kcal


def get_profile(db: Session, user: User) -> Profile:
    profile = db.get(Profile, user.id)
    if profile is None:
        profile = Profile(user_id=user.id)
        db.add(profile)
        db.commit()
    return profile


def weight_on(db: Session, user_id: int, on: date | None = None) -> float | None:
    """Último peso registrado hasta esa fecha (o el primero que exista si no hay anterior)."""
    q = select(BodyLog.weight_kg).where(BodyLog.user_id == user_id, BodyLog.weight_kg.is_not(None))
    if on is not None:
        w = db.scalar(q.where(BodyLog.log_date <= on).order_by(BodyLog.log_date.desc(), BodyLog.id.desc()).limit(1))
        if w is not None:
            return w
    return db.scalar(q.order_by(BodyLog.log_date.desc(), BodyLog.id.desc()).limit(1))


def steps_on(db: Session, user_id: int, on: date) -> StepLog | None:
    return db.scalar(select(StepLog).where(StepLog.user_id == user_id, StepLog.log_date == on))


def consumed_by_day(db: Session, user_id: int, start: date, end: date) -> dict[date, float]:
    rows = db.execute(
        select(FoodLog.log_date, func.coalesce(func.sum(FoodLog.kcal), 0))
        .where(FoodLog.user_id == user_id, FoodLog.log_date >= start, FoodLog.log_date <= end)
        .group_by(FoodLog.log_date)
    ).all()
    return {d: float(k) for d, k in rows}


def planned_kcal_on(db: Session, user_id: int, on: date) -> float | None:
    """Kcal planeadas para ese día según la semana de menú más reciente que lo cubra."""
    week = db.scalar(
        select(MealPlanWeek)
        .where(
            MealPlanWeek.user_id == user_id,
            MealPlanWeek.start_date <= on,
            MealPlanWeek.start_date > on - timedelta(days=7),
        )
        .order_by(MealPlanWeek.created_at.desc())
        .limit(1)
    )
    if week is None:
        return None
    idx = (on - week.start_date).days
    total = db.scalar(
        select(func.coalesce(func.sum(MealPlanItem.kcal), 0)).where(
            MealPlanItem.week_id == week.id, MealPlanItem.day_index == idx
        )
    )
    return float(total)


def expenditure_on(db: Session, user: User, profile: Profile, on: date) -> dict | None:
    step = steps_on(db, user.id, on)
    return daily_expenditure(
        weight_kg=weight_on(db, user.id, on),
        height_cm=profile.height_cm,
        birth=profile.birth_date,
        sex=profile.sex,
        activity_factor=profile.activity_factor,
        steps=step.steps if step else 0,
        on=on,
    )


def day_summary(db: Session, user: User, on: date) -> dict:
    profile = get_profile(db, user)
    logs = db.scalars(select(FoodLog).where(FoodLog.user_id == user.id, FoodLog.log_date == on)).all()
    consumed = sum(l.kcal for l in logs)
    exp = expenditure_on(db, user, profile, on)
    step = steps_on(db, user.id, on)
    steps = step.steps if step else 0
    water = db.scalar(
        select(func.coalesce(func.sum(WaterLog.ml), 0)).where(WaterLog.user_id == user.id, WaterLog.log_date == on)
    )
    return {
        "date": on,
        "consumed_kcal": round(consumed, 1),
        "planned_kcal": planned_kcal_on(db, user.id, on),
        "target_kcal": profile.target_kcal,
        "bmr": exp["bmr"] if exp else None,
        "base_expenditure": exp["base"] if exp else None,
        "steps": steps,
        "steps_kcal": exp["steps_kcal"] if exp else None,
        "expenditure_kcal": exp["total"] if exp else None,
        "deficit_kcal": round(exp["total"] - consumed, 1) if exp else None,
        "water_ml": int(water or 0),
        "water_goal_ml": profile.water_goal_ml,
        "step_goal": profile.step_goal,
        "protein_g": round(sum(l.protein_g or 0 for l in logs), 1),
        "carbs_g": round(sum(l.carbs_g or 0 for l in logs), 1),
        "fat_g": round(sum(l.fat_g or 0 for l in logs), 1),
        "disclaimer": DEFICIT_DISCLAIMER,
    }


def steps_estimate(db: Session, user: User, steps: int, on: date) -> dict:
    profile = get_profile(db, user)
    weight = weight_on(db, user.id, on)
    if profile.height_cm and weight:
        e = steps_kcal(steps, profile.height_cm, weight)
        return {"stride_m": e.stride_m, "distance_km": e.distance_km, "minutes": e.minutes,
                "kcal": e.kcal, "disclaimer": e.disclaimer}
    return {"stride_m": None, "distance_km": None, "minutes": None, "kcal": None,
            "disclaimer": "Agrega tu estatura en el perfil y registra tu peso para calcular las calorías."}
