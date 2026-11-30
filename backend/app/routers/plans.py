import unicodedata
from datetime import date, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from starlette.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import FoodLog, MealPlanItem, MealPlanWeek, User
from ..schemas import (
    FoodLogOut, PlanDayOut, PlanItemIn, PlanItemOut, PlanWeekOut, PlanWeekSummary, PlanWeekUpdate, RepeatIn,
)
from ..security import get_current_user
from ..services.ai import _num, clean_ingredients, parse_meal_plan_pdf
from ..services.calc import DEFICIT_DISCLAIMER
from ..services.energy import consumed_by_day, expenditure_on, get_profile
from .logs import to_out

settings = get_settings()
router = APIRouter(prefix="/plans", tags=["menú semanal"])

WEEKDAYS = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
MEALS = {"desayuno", "comida", "snack", "cena"}
MEAL_ORDER = {"desayuno": 0, "comida": 1, "snack": 2, "cena": 3, "otro": 4}


def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn").strip()


def _next_weekday(name: str | None) -> date:
    """Próxima fecha (hoy incluido) que cae en ese día de la semana."""
    today = date.today()
    if name and _norm(name) in WEEKDAYS:
        target = WEEKDAYS.index(_norm(name))
        return today + timedelta(days=(target - today.weekday()) % 7)
    return today


def _own_week(db: Session, user: User, week_id: int) -> MealPlanWeek:
    week = db.get(MealPlanWeek, week_id)
    if week is None or week.user_id != user.id:
        raise HTTPException(404, "Semana no encontrada")
    return week


def _own_item(db: Session, user: User, item_id: int) -> MealPlanItem:
    item = db.get(MealPlanItem, item_id)
    if item is None or item.week.user_id != user.id:
        raise HTTPException(404, "Comida del plan no encontrada")
    return item


def _summary(week: MealPlanWeek) -> PlanWeekSummary:
    return PlanWeekSummary(
        id=week.id, name=week.name, start_date=week.start_date, end_date=week.start_date + timedelta(days=6),
        planned_kcal=round(sum(i.kcal for i in week.items), 1), source_week_id=week.source_week_id,
    )


def _detail(db: Session, user: User, week: MealPlanWeek) -> PlanWeekOut:
    profile = get_profile(db, user)
    end = week.start_date + timedelta(days=6)
    consumed = consumed_by_day(db, user.id, week.start_date, end)
    item_ids = [i.id for i in week.items]
    logged = set()
    if item_ids:
        logged = set(db.scalars(select(FoodLog.plan_item_id).where(
            FoodLog.user_id == user.id, FoodLog.plan_item_id.in_(item_ids))).all())
    today = date.today()

    days, tot_plan, tot_cons, tot_exp, tot_pdef, tot_rdef = [], 0.0, 0.0, 0.0, 0.0, 0.0
    exp_known = True
    for idx in range(7):
        d = week.start_date + timedelta(days=idx)
        items = sorted([i for i in week.items if i.day_index == idx],
                       key=lambda i: (MEAL_ORDER.get(i.meal_type, 9), i.position))
        planned = sum(i.kcal for i in items)
        cons = consumed.get(d, 0.0)
        exp = expenditure_on(db, user, profile, d)
        exp_total = exp["total"] if exp else None
        if exp_total is None:
            exp_known = False
        # El déficit real solo tiene sentido para días que ya pasaron o son hoy
        real_def = round(exp_total - cons, 1) if (exp_total is not None and d <= today) else None
        plan_def = round(exp_total - planned, 1) if exp_total is not None else None
        tot_plan += planned
        tot_cons += cons
        tot_exp += exp_total or 0
        tot_pdef += plan_def or 0
        tot_rdef += real_def or 0
        days.append(PlanDayOut(
            day_index=idx, date=d, planned_kcal=round(planned, 1), consumed_kcal=round(cons, 1),
            expenditure_kcal=exp_total, planned_deficit=plan_def, real_deficit=real_def,
            items=[PlanItemOut(**PlanItemIn.model_validate(i, from_attributes=True).model_dump(),
                               id=i.id, logged=i.id in logged) for i in items],
        ))

    s = _summary(week)
    return PlanWeekOut(
        **s.model_dump(), notes=week.notes, consumed_kcal=round(tot_cons, 1),
        expenditure_kcal=round(tot_exp, 1) if exp_known else None,
        planned_deficit=round(tot_pdef, 1) if exp_known else None,
        real_deficit=round(tot_rdef, 1) if exp_known and week.start_date <= today else None,
        days=days, disclaimer=DEFICIT_DISCLAIMER,
    )


@router.post("/import-pdf", response_model=PlanWeekOut, status_code=201)
async def import_pdf(
    file: UploadFile = File(...),
    start_date: date | None = Form(None),
    provider: str | None = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Lee el PDF con IA y crea una semana de menú. Si no mandas start_date, usa la próxima fecha
    que coincida con el primer día del PDF (p. ej. el próximo miércoles)."""
    if file.content_type not in ("application/pdf", "application/octet-stream"):
        raise HTTPException(415, "Sube un archivo PDF")
    data = await file.read()
    if len(data) > settings.max_pdf_bytes:
        raise HTTPException(413, "El PDF es muy grande (máx. 10 MB)")
    if not data.startswith(b"%PDF"):
        raise HTTPException(415, "El archivo no parece un PDF")

    parsed = await run_in_threadpool(parse_meal_plan_pdf, data, provider)
    start = start_date or _next_weekday(parsed.get("first_day_name"))
    week = MealPlanWeek(user_id=user.id, name=str(parsed.get("name") or file.filename or "Mi plan")[:200],
                        start_date=start, notes=parsed.get("notes"))
    for day in parsed.get("days", []):
        try:
            idx = int(day.get("day_index", 0))
        except (TypeError, ValueError):
            continue
        if not 0 <= idx <= 6:
            continue
        for pos, meal in enumerate(day.get("meals", [])):
            mt = _norm(str(meal.get("meal_type", "")))
            kcal = _num(meal.get("kcal"))
            week.items.append(MealPlanItem(
                day_index=idx, position=pos,
                meal_type=mt if mt in MEALS else "otro",
                description=str(meal.get("description") or "").strip() or "—",
                kcal=kcal or 0.0,
                is_free=bool(meal.get("is_free")),
                ingredients=clean_ingredients(meal.get("ingredients")),
            ))
    if not week.items:
        raise HTTPException(422, "No se encontraron comidas en el PDF")
    db.add(week)
    db.commit()
    return _detail(db, user, week)


@router.post("", response_model=PlanWeekOut, status_code=201)
def create_empty(data: PlanWeekUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    week = MealPlanWeek(user_id=user.id, name=data.name or "Semana nueva",
                        start_date=data.start_date or date.today(), notes=data.notes)
    db.add(week)
    db.commit()
    return _detail(db, user, week)


@router.get("", response_model=list[PlanWeekSummary])
def list_weeks(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    weeks = db.scalars(select(MealPlanWeek).where(MealPlanWeek.user_id == user.id)
                       .order_by(MealPlanWeek.start_date.desc())).all()
    return [_summary(w) for w in weeks]


@router.get("/current", response_model=PlanWeekOut, responses={204: {"description": "No hay semana activa"}})
def current_week(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    today = date.today()
    week = db.scalar(select(MealPlanWeek).where(
        MealPlanWeek.user_id == user.id, MealPlanWeek.start_date <= today,
        MealPlanWeek.start_date > today - timedelta(days=7)).order_by(MealPlanWeek.created_at.desc()).limit(1))
    return _detail(db, user, week) if week else Response(status_code=204)


@router.get("/{week_id}", response_model=PlanWeekOut)
def get_week(week_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _detail(db, user, _own_week(db, user, week_id))


@router.patch("/{week_id}", response_model=PlanWeekOut)
def update_week(week_id: int, data: PlanWeekUpdate, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    week = _own_week(db, user, week_id)
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(week, k, v)
    db.commit()
    return _detail(db, user, week)


@router.delete("/{week_id}", status_code=204)
def delete_week(week_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.delete(_own_week(db, user, week_id))
    db.commit()
    return Response(status_code=204)


@router.post("/{week_id}/repeat", response_model=list[PlanWeekSummary], status_code=201)
def repeat_week(week_id: int, data: RepeatIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Copia el menú a las siguientes N semanas."""
    src = _own_week(db, user, week_id)
    first = data.start_date or src.start_date + timedelta(days=7)
    created = []
    for k in range(data.times):
        w = MealPlanWeek(user_id=user.id, name=src.name, start_date=first + timedelta(days=7 * k),
                         source_week_id=src.id, notes=src.notes)
        for i in src.items:
            w.items.append(MealPlanItem(day_index=i.day_index, position=i.position, meal_type=i.meal_type,
                                        description=i.description, kcal=i.kcal, is_free=i.is_free,
                                        ingredients=list(i.ingredients or [])))
        db.add(w)
        created.append(w)
    db.commit()
    return [_summary(w) for w in created]


@router.post("/{week_id}/items", response_model=PlanWeekOut, status_code=201)
def add_item(week_id: int, data: PlanItemIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    week = _own_week(db, user, week_id)
    item = MealPlanItem(**data.model_dump(exclude={"ingredients"}))
    item.ingredients = [i.model_dump() for i in data.ingredients]
    week.items.append(item)
    db.commit()
    return _detail(db, user, week)


@router.put("/items/{item_id}", response_model=PlanWeekOut)
def update_item(item_id: int, data: PlanItemIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = _own_item(db, user, item_id)
    for k, v in data.model_dump(exclude={"ingredients"}).items():
        setattr(item, k, v)
    item.ingredients = [i.model_dump() for i in data.ingredients]
    db.commit()
    return _detail(db, user, item.week)


@router.delete("/items/{item_id}", response_model=PlanWeekOut)
def delete_item(item_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = _own_item(db, user, item_id)
    week = item.week
    week.items.remove(item)
    db.commit()
    return _detail(db, user, week)


@router.post("/items/{item_id}/log", response_model=FoodLogOut, status_code=201)
def log_item(item_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Marca una comida del plan como 'ya la comí' y la pasa al diario."""
    item = _own_item(db, user, item_id)
    name = item.description.split("\n")[0][:200]
    log = FoodLog(
        user_id=user.id, log_date=item.week.start_date + timedelta(days=item.day_index),
        meal_type=item.meal_type, name=name, kcal=item.kcal, ingredients=list(item.ingredients or []),
        source="plan", plan_item_id=item.id, notes=item.description if len(item.description) > len(name) else None,
    )
    db.add(log)
    db.commit()
    return to_out(log)
