"""Cálculos de energía. Todo son ESTIMACIONES con fórmulas estándar."""

from dataclasses import dataclass
from datetime import date

# Caminata "normal" en terreno plano
WALK_SPEED_KMH = 4.8
WALK_MET = 3.5  # Compendium of Physical Activities, caminar ~4.8 km/h
STRIDE_FACTOR = 0.415  # largo de zancada ≈ estatura × 0.415

STEPS_DISCLAIMER = (
    "Estimación suponiendo caminata normal (~4.8 km/h) en terreno plano. "
    "Zancada ≈ estatura × 0.415 y MET 3.5; solo se cuentan las calorías EXTRA "
    "a las que ya gastas en reposo (MET 3.5 − 1). El gasto real cambia con la "
    "velocidad, las pendientes, la carga y tu cuerpo."
)

DEFICIT_DISCLAIMER = (
    "Gasto = metabolismo basal (Mifflin-St Jeor) × factor de actividad + calorías "
    "estimadas por pasos. Déficit = gasto − lo que comiste. Son estimaciones."
)


def bmi(weight_kg: float, height_cm: float) -> tuple[float, str]:
    """IMC = peso / estatura² (m). Categorías de la OMS para adultos."""
    value = weight_kg / (height_cm / 100) ** 2
    if value < 18.5:
        cat = "Bajo peso"
    elif value < 25:
        cat = "Peso normal"
    elif value < 30:
        cat = "Sobrepeso"
    elif value < 35:
        cat = "Obesidad I"
    elif value < 40:
        cat = "Obesidad II"
    else:
        cat = "Obesidad III"
    return round(value, 1), cat


def age_on(birth: date, on: date) -> int:
    return on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))


def bmr_mifflin(weight_kg: float, height_cm: float, age: int, sex: str) -> float:
    base = 10 * weight_kg + 6.25 * height_cm - 5 * age
    return base + 5 if sex.upper() == "M" else base - 161


@dataclass
class StepEstimate:
    steps: int
    stride_m: float
    distance_km: float
    minutes: float
    kcal: float
    disclaimer: str = STEPS_DISCLAIMER


def steps_kcal(steps: int, height_cm: float, weight_kg: float) -> StepEstimate:
    stride_m = height_cm * STRIDE_FACTOR / 100
    distance_km = steps * stride_m / 1000
    hours = distance_km / WALK_SPEED_KMH
    # kcal = MET × kg × horas (1 MET ≈ 1 kcal/kg/h). Usamos MET neto para no duplicar el basal.
    kcal = (WALK_MET - 1) * weight_kg * hours
    return StepEstimate(
        steps=steps,
        stride_m=round(stride_m, 3),
        distance_km=round(distance_km, 2),
        minutes=round(hours * 60, 1),
        kcal=round(kcal, 1),
    )


def daily_expenditure(
    *, weight_kg: float | None, height_cm: float | None, birth: date | None, sex: str | None,
    activity_factor: float, steps: int, on: date,
) -> dict | None:
    """Devuelve None si faltan datos del perfil."""
    if not (weight_kg and height_cm and birth and sex):
        return None
    bmr = bmr_mifflin(weight_kg, height_cm, age_on(birth, on), sex)
    base = bmr * activity_factor
    walk = steps_kcal(steps, height_cm, weight_kg).kcal if steps else 0.0
    return {"bmr": round(bmr, 1), "base": round(base, 1), "steps_kcal": round(walk, 1), "total": round(base + walk, 1)}
