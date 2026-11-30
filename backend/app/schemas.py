from datetime import date, time

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth ----------
USERNAME_PATTERN = r"^[a-zA-Z0-9._-]{3,30}$"


class RegisterIn(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN, description="3 a 30 letras, números, punto, guion o guion bajo")
    password: str = Field(min_length=6, max_length=72)
    name: str | None = Field(default=None, max_length=120)  # opcional; si no lo mandas se usa el usuario


class LoginIn(BaseModel):
    username: str
    password: str


class UserOut(ORM):
    id: int
    username: str
    name: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------- Perfil ----------
class ProfileIn(BaseModel):
    sex: str | None = Field(default=None, pattern="^[FM]$")
    birth_date: date | None = None
    height_cm: float | None = Field(default=None, gt=50, lt=260)
    activity_factor: float = Field(default=1.2, ge=1.0, le=2.0)
    target_kcal: int | None = Field(default=None, gt=0)
    water_goal_ml: int = Field(default=2000, gt=0)
    step_goal: int = Field(default=8000, gt=0)
    sensitive_mode: bool = False


class ProfileOut(ProfileIn, ORM):
    current_weight_kg: float | None = None
    bmr: float | None = None
    bmi: float | None = None
    bmi_category: str | None = None
    complete: bool = False


class SensitiveIn(BaseModel):
    sensitive_mode: bool


# ---------- Alimentos (catálogo) ----------
class FoodIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    brand: str | None = None
    kcal_per_100g: float = Field(ge=0)
    protein_per_100g: float | None = Field(default=None, ge=0)
    carbs_per_100g: float | None = Field(default=None, ge=0)
    fat_per_100g: float | None = Field(default=None, ge=0)
    default_grams: float | None = Field(default=None, gt=0)
    barcode: str | None = Field(default=None, max_length=32)
    source: str = Field(default="manual", pattern="^(manual|off|usda|ia)$")
    external_id: str | None = Field(default=None, max_length=64)


class FoodOut(FoodIn, ORM):
    id: int


class FoodResult(BaseModel):
    """Resultado de búsqueda: de tu catálogo (id lleno) o de una base pública (id vacío)."""
    id: int | None = None
    source: str  # mine | off | usda
    external_id: str | None = None
    barcode: str | None = None
    name: str
    brand: str | None = None
    kcal_per_100g: float
    protein_per_100g: float | None = None
    carbs_per_100g: float | None = None
    fat_per_100g: float | None = None
    default_grams: float | None = None


# ---------- Diario ----------
class Ingredient(BaseModel):
    name: str
    grams: float | None = None
    kcal: float | None = None


class FoodLogIn(BaseModel):
    log_date: date
    log_time: time | None = None
    meal_type: str = Field(default="otro", pattern="^(desayuno|comida|snack|cena|otro)$")
    name: str = Field(min_length=1, max_length=200)
    grams: float | None = Field(default=None, ge=0)
    # Si mandas kcal_per_100g + grams y NO mandas kcal, el servidor la calcula.
    kcal_per_100g: float | None = Field(default=None, ge=0)
    kcal: float | None = Field(default=None, ge=0)
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None
    ingredients: list[Ingredient] = []
    photo_id: int | None = None
    source: str = Field(default="manual", pattern="^(manual|ia|plan)$")
    ai_confidence: str | None = None
    notes: str | None = None
    food_id: int | None = None
    plan_item_id: int | None = None
    save_to_catalog: bool = False  # guarda el producto en tu catálogo para reusarlo


class FoodLogOut(ORM):
    id: int
    log_date: date
    log_time: time | None
    meal_type: str
    name: str
    grams: float | None
    kcal_per_100g: float | None
    kcal: float
    protein_g: float | None
    carbs_g: float | None
    fat_g: float | None
    ingredients: list[Ingredient]
    photo_id: int | None
    has_photo: bool
    source: str
    ai_confidence: str | None
    notes: str | None
    food_id: int | None
    plan_item_id: int | None


class DiaryDay(BaseModel):
    date: date
    total_kcal: float
    entries: list[FoodLogOut]


# ---------- IA ----------
class PhotoAnalysisOut(BaseModel):
    photo_id: int
    name: str
    ingredients: list[Ingredient]
    total_grams: float | None
    kcal: float
    protein_g: float | None
    carbs_g: float | None
    fat_g: float | None
    is_packaged: bool
    kcal_per_100g: float | None
    confidence: str | None
    notes: str | None


# ---------- Plan semanal ----------
class PlanItemIn(BaseModel):
    day_index: int = Field(ge=0, le=6)
    meal_type: str = Field(pattern="^(desayuno|comida|snack|cena|otro)$")
    description: str
    kcal: float = Field(default=0, ge=0)
    is_free: bool = False
    ingredients: list[Ingredient] = []
    position: int = 0


class PlanItemOut(PlanItemIn, ORM):
    id: int
    logged: bool = False


class PlanDayOut(BaseModel):
    day_index: int
    date: date
    planned_kcal: float
    consumed_kcal: float
    expenditure_kcal: float | None
    planned_deficit: float | None
    real_deficit: float | None
    items: list[PlanItemOut]


class PlanWeekSummary(ORM):
    id: int
    name: str
    start_date: date
    end_date: date
    planned_kcal: float
    source_week_id: int | None


class PlanWeekOut(PlanWeekSummary):
    notes: str | None
    consumed_kcal: float
    expenditure_kcal: float | None
    planned_deficit: float | None
    real_deficit: float | None
    days: list[PlanDayOut]
    disclaimer: str


class PlanWeekUpdate(BaseModel):
    name: str | None = None
    start_date: date | None = None
    notes: str | None = None


class RepeatIn(BaseModel):
    times: int = Field(default=1, ge=1, le=12)
    # Si no lo mandas, empieza justo después de la semana original
    start_date: date | None = None


# ---------- Agua ----------
class WaterIn(BaseModel):
    log_date: date
    ml: int = Field(gt=0, le=5000)


class WaterOut(WaterIn, ORM):
    id: int


class WaterDay(BaseModel):
    date: date
    total_ml: int
    goal_ml: int
    entries: list[WaterOut]


# ---------- Cuerpo ----------
class BodyIn(BaseModel):
    log_date: date
    weight_kg: float | None = Field(default=None, gt=20, lt=400)
    waist_cm: float | None = None
    hip_cm: float | None = None
    chest_cm: float | None = None
    arm_cm: float | None = None
    thigh_cm: float | None = None
    notes: str | None = None


class BodyOut(BodyIn, ORM):
    id: int


# ---------- Pasos ----------
class StepsIn(BaseModel):
    steps: int = Field(ge=0, le=200000)
    source: str = Field(default="manual", pattern="^(manual|sensor)$")


class StepsOut(BaseModel):
    date: date
    steps: int
    source: str
    goal: int
    stride_m: float | None
    distance_km: float | None
    minutes: float | None
    kcal: float | None
    disclaimer: str


# ---------- Resumen ----------
class DaySummary(BaseModel):
    date: date
    consumed_kcal: float
    planned_kcal: float | None
    target_kcal: int | None
    bmr: float | None
    base_expenditure: float | None
    steps: int
    steps_kcal: float | None
    expenditure_kcal: float | None
    deficit_kcal: float | None
    water_ml: int
    water_goal_ml: int
    step_goal: int
    protein_g: float
    carbs_g: float
    fat_g: float
    disclaimer: str


class WeekSummary(BaseModel):
    start_date: date
    days: list[DaySummary]
    consumed_kcal: float
    expenditure_kcal: float | None
    deficit_kcal: float | None
    # 7700 kcal ≈ 1 kg de grasa (aprox. muy general)
    estimated_fat_kg: float | None
    disclaimer: str