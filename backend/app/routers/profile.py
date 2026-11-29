from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas import ProfileIn, ProfileOut, SensitiveIn
from ..security import get_current_user
from ..services.calc import age_on, bmi, bmr_mifflin
from ..services.energy import get_profile, weight_on

router = APIRouter(prefix="/profile", tags=["perfil"])


def _out(db: Session, user: User) -> ProfileOut:
    p = get_profile(db, user)
    weight = weight_on(db, user.id)
    out = ProfileOut.model_validate(p)
    out.current_weight_kg = weight
    out.complete = bool(p.sex and p.birth_date and p.height_cm and weight)
    if weight and p.height_cm:
        out.bmi, out.bmi_category = bmi(weight, p.height_cm)
    if out.complete:
        out.bmr = round(bmr_mifflin(weight, p.height_cm, age_on(p.birth_date, date.today()), p.sex), 1)
    return out


@router.get("", response_model=ProfileOut)
def read_profile(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _out(db, user)


@router.put("", response_model=ProfileOut)
def update_profile(data: ProfileIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    p = get_profile(db, user)
    for k, v in data.model_dump().items():
        setattr(p, k, v)
    db.commit()
    return _out(db, user)


@router.patch("/sensitive", response_model=ProfileOut)
def toggle_sensitive(data: SensitiveIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    p = get_profile(db, user)
    p.sensitive_mode = data.sensitive_mode
    db.commit()
    return _out(db, user)
