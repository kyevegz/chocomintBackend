from datetime import date, datetime, time

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

MEAL_TYPES = ("desayuno", "comida", "snack", "cena", "otro")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    profile: Mapped["Profile"] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")


class Profile(Base):
    __tablename__ = "profiles"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    sex: Mapped[str | None] = mapped_column(String(1))  # "F" o "M"
    birth_date: Mapped[date | None] = mapped_column(Date)
    height_cm: Mapped[float | None] = mapped_column(Float)
    # Factor de actividad SIN contar caminata (los pasos se suman aparte). 1.2 = sedentario.
    activity_factor: Mapped[float] = mapped_column(Float, default=1.2)
    target_kcal: Mapped[int | None] = mapped_column(Integer)
    water_goal_ml: Mapped[int] = mapped_column(Integer, default=2000)
    step_goal: Mapped[int] = mapped_column(Integer, default=8000)
    sensitive_mode: Mapped[bool] = mapped_column(Boolean, default=False)

    user: Mapped[User] = relationship(back_populates="profile")


class Photo(Base):
    __tablename__ = "photos"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    mime: Mapped[str] = mapped_column(String(50))
    url: Mapped[str | None] = mapped_column(String(500))  # dirección https en Cloudinary
    public_id: Mapped[str | None] = mapped_column(String(255))  # id en Cloudinary (para borrarla)
    content: Mapped[bytes | None] = mapped_column(LargeBinary)  # solo fotos viejas guardadas antes en Neon
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Food(Base):
    """Catálogo personal: productos/alimentos que reutilizas (p. ej. con kcal por 100 g de la etiqueta)."""

    __tablename__ = "foods"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    brand: Mapped[str | None] = mapped_column(String(120))
    kcal_per_100g: Mapped[float] = mapped_column(Float)
    protein_per_100g: Mapped[float | None] = mapped_column(Float)
    carbs_per_100g: Mapped[float | None] = mapped_column(Float)
    fat_per_100g: Mapped[float | None] = mapped_column(Float)
    default_grams: Mapped[float | None] = mapped_column(Float)
    barcode: Mapped[str | None] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(String(10), default="manual")  # manual | off | usda | ia
    external_id: Mapped[str | None] = mapped_column(String(64))  # código OFF o fdcId de USDA
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FoodLog(Base):
    """Cada cosa que comiste: es el diario."""

    __tablename__ = "food_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    log_date: Mapped[date] = mapped_column(Date, index=True)
    log_time: Mapped[time | None] = mapped_column(Time)
    meal_type: Mapped[str] = mapped_column(String(20), default="otro")
    name: Mapped[str] = mapped_column(String(200))
    grams: Mapped[float | None] = mapped_column(Float)
    kcal_per_100g: Mapped[float | None] = mapped_column(Float)
    kcal: Mapped[float] = mapped_column(Float)
    protein_g: Mapped[float | None] = mapped_column(Float)
    carbs_g: Mapped[float | None] = mapped_column(Float)
    fat_g: Mapped[float | None] = mapped_column(Float)
    # Lista de {"name": str, "grams": float|None, "kcal": float|None}
    ingredients: Mapped[list] = mapped_column(JSON, default=list)
    photo_id: Mapped[int | None] = mapped_column(ForeignKey("photos.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | ia | plan
    ai_confidence: Mapped[str | None] = mapped_column(String(10))  # baja | media | alta
    notes: Mapped[str | None] = mapped_column(Text)
    food_id: Mapped[int | None] = mapped_column(ForeignKey("foods.id", ondelete="SET NULL"))
    plan_item_id: Mapped[int | None] = mapped_column(ForeignKey("meal_plan_items.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MealPlanWeek(Base):
    __tablename__ = "meal_plan_weeks"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    start_date: Mapped[date] = mapped_column(Date, index=True)
    source_week_id: Mapped[int | None] = mapped_column(ForeignKey("meal_plan_weeks.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    items: Mapped[list["MealPlanItem"]] = relationship(
        back_populates="week", cascade="all, delete-orphan", order_by=lambda: [MealPlanItem.day_index, MealPlanItem.position]
    )


class MealPlanItem(Base):
    __tablename__ = "meal_plan_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    week_id: Mapped[int] = mapped_column(ForeignKey("meal_plan_weeks.id", ondelete="CASCADE"), index=True)
    day_index: Mapped[int] = mapped_column(Integer)  # 0..6 a partir de start_date
    position: Mapped[int] = mapped_column(Integer, default=0)
    meal_type: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text)
    kcal: Mapped[float] = mapped_column(Float, default=0)
    is_free: Mapped[bool] = mapped_column(Boolean, default=False)  # "Libre" en el plan
    ingredients: Mapped[list] = mapped_column(JSON, default=list)

    week: Mapped[MealPlanWeek] = relationship(back_populates="items")


class WaterLog(Base):
    __tablename__ = "water_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    log_date: Mapped[date] = mapped_column(Date, index=True)
    ml: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BodyLog(Base):
    __tablename__ = "body_logs"
    __table_args__ = (UniqueConstraint("user_id", "log_date", name="uq_body_user_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    log_date: Mapped[date] = mapped_column(Date, index=True)
    weight_kg: Mapped[float | None] = mapped_column(Float)
    waist_cm: Mapped[float | None] = mapped_column(Float)
    hip_cm: Mapped[float | None] = mapped_column(Float)
    chest_cm: Mapped[float | None] = mapped_column(Float)
    arm_cm: Mapped[float | None] = mapped_column(Float)
    thigh_cm: Mapped[float | None] = mapped_column(Float)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StepLog(Base):
    __tablename__ = "step_logs"
    __table_args__ = (UniqueConstraint("user_id", "log_date", name="uq_steps_user_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    log_date: Mapped[date] = mapped_column(Date, index=True)
    steps: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(20), default="manual")  # sensor | manual