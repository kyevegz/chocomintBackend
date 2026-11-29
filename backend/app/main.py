from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import models  # noqa: F401  (registra las tablas)
from .database import Base, engine
from .routers import tracking
from .routers import auth
from .routers import foods
from .routers import logs
from .routers import photos
from .routers import plans
from .routers import profile

# Crea las tablas si no existen (suficiente para el proyecto; en producción grande usarías Alembic)
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Chocomint API",
    description="Backend de la app de seguimiento de dieta. Todas las calorías son estimaciones.",
    version="1.0.0",
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for r in (auth.router, profile.router, foods.router, logs.router, photos.router, plans.router, tracking.router):
    app.include_router(r)


@app.get("/health", tags=["sistema"])
def health():
    """Render lo usa para saber si el servidor está vivo. También sirve para 'despertarlo'."""
    return {"ok": True}
