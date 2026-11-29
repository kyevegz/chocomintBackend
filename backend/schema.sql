-- =====================================================================
--  Chocomint · Esquema de base de datos (PostgreSQL / Neon)
--  Pégalo en Neon → SQL Editor → Run.
--  Es seguro correrlo varias veces (usa IF NOT EXISTS).
--
--  Sobre JWT: los tokens NO se guardan en la base. El backend los firma
--  con JWT_SECRET y los verifica sin consultar ninguna tabla. Aquí solo
--  se guarda el hash bcrypt de la contraseña (users.password_hash).
-- =====================================================================

-- ---------- Usuarios (login) ----------
CREATE TABLE IF NOT EXISTS users (
    id             SERIAL PRIMARY KEY,
    username       VARCHAR(50)  NOT NULL UNIQUE,       -- se guarda en minúsculas
    name           VARCHAR(120) NOT NULL,
    password_hash  VARCHAR(255) NOT NULL,          -- bcrypt, nunca la contraseña en texto
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_users_username ON users (username);

-- ---------- Perfil (datos para los cálculos) ----------
CREATE TABLE IF NOT EXISTS profiles (
    user_id          INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    sex              VARCHAR(1) CHECK (sex IN ('F', 'M')),
    birth_date       DATE,
    height_cm        DOUBLE PRECISION,
    activity_factor  DOUBLE PRECISION NOT NULL DEFAULT 1.2,   -- 1.2 = sedentaria (los pasos se suman aparte)
    target_kcal      INTEGER,
    water_goal_ml    INTEGER NOT NULL DEFAULT 2000,
    step_goal        INTEGER NOT NULL DEFAULT 8000,
    sensitive_mode   BOOLEAN NOT NULL DEFAULT FALSE           -- oculta peso y medidas
);

-- ---------- Fotos de comida ----------
CREATE TABLE IF NOT EXISTS photos (
    id          SERIAL PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mime        VARCHAR(50) NOT NULL,
    content     BYTEA NOT NULL,                     -- la imagen comprimida (~150 KB)
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_photos_user_id ON photos (user_id);

-- ---------- Mis productos (catálogo con kcal por 100 g) ----------
CREATE TABLE IF NOT EXISTS foods (
    id                SERIAL PRIMARY KEY,
    user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name              VARCHAR(200) NOT NULL,
    brand             VARCHAR(120),
    kcal_per_100g     DOUBLE PRECISION NOT NULL,
    protein_per_100g  DOUBLE PRECISION,
    carbs_per_100g    DOUBLE PRECISION,
    fat_per_100g      DOUBLE PRECISION,
    default_grams     DOUBLE PRECISION,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_foods_user_id ON foods (user_id);

-- ---------- Menú semanal (del PDF) ----------
CREATE TABLE IF NOT EXISTS meal_plan_weeks (
    id              SERIAL PRIMARY KEY,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name            VARCHAR(200) NOT NULL,
    start_date      DATE NOT NULL,
    source_week_id  INTEGER REFERENCES meal_plan_weeks(id) ON DELETE SET NULL,  -- si es copia ("Repetir semana")
    notes           TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_meal_plan_weeks_user_id ON meal_plan_weeks (user_id);
CREATE INDEX IF NOT EXISTS ix_meal_plan_weeks_start_date ON meal_plan_weeks (start_date);

CREATE TABLE IF NOT EXISTS meal_plan_items (
    id           SERIAL PRIMARY KEY,
    week_id      INTEGER NOT NULL REFERENCES meal_plan_weeks(id) ON DELETE CASCADE,
    day_index    INTEGER NOT NULL CHECK (day_index BETWEEN 0 AND 6),
    position     INTEGER NOT NULL DEFAULT 0,
    meal_type    VARCHAR(20) NOT NULL,             -- desayuno | comida | snack | cena | otro
    description  TEXT NOT NULL,
    kcal         DOUBLE PRECISION NOT NULL DEFAULT 0,
    is_free      BOOLEAN NOT NULL DEFAULT FALSE,   -- "Libre" en el plan
    ingredients  JSON NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS ix_meal_plan_items_week_id ON meal_plan_items (week_id);

-- ---------- Diario de comidas ----------
CREATE TABLE IF NOT EXISTS food_logs (
    id             SERIAL PRIMARY KEY,
    user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    log_date       DATE NOT NULL,
    log_time       TIME,
    meal_type      VARCHAR(20) NOT NULL DEFAULT 'otro',
    name           VARCHAR(200) NOT NULL,
    grams          DOUBLE PRECISION,
    kcal_per_100g  DOUBLE PRECISION,
    kcal           DOUBLE PRECISION NOT NULL,
    protein_g      DOUBLE PRECISION,
    carbs_g        DOUBLE PRECISION,
    fat_g          DOUBLE PRECISION,
    ingredients    JSON NOT NULL DEFAULT '[]',     -- [{"name":..., "grams":..., "kcal":...}]
    photo_id       INTEGER REFERENCES photos(id) ON DELETE SET NULL,
    source         VARCHAR(20) NOT NULL DEFAULT 'manual',   -- manual | ia | plan
    ai_confidence  VARCHAR(10),                              -- baja | media | alta
    notes          TEXT,
    food_id        INTEGER REFERENCES foods(id) ON DELETE SET NULL,
    plan_item_id   INTEGER REFERENCES meal_plan_items(id) ON DELETE SET NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_food_logs_user_id ON food_logs (user_id);
CREATE INDEX IF NOT EXISTS ix_food_logs_log_date ON food_logs (log_date);

-- ---------- Agua ----------
CREATE TABLE IF NOT EXISTS water_logs (
    id          SERIAL PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    log_date    DATE NOT NULL,
    ml          INTEGER NOT NULL CHECK (ml > 0),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_water_logs_user_id ON water_logs (user_id);
CREATE INDEX IF NOT EXISTS ix_water_logs_log_date ON water_logs (log_date);

-- ---------- Peso y medidas ----------
CREATE TABLE IF NOT EXISTS body_logs (
    id          SERIAL PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    log_date    DATE NOT NULL,
    weight_kg   DOUBLE PRECISION,
    waist_cm    DOUBLE PRECISION,
    hip_cm      DOUBLE PRECISION,
    chest_cm    DOUBLE PRECISION,
    arm_cm      DOUBLE PRECISION,
    thigh_cm    DOUBLE PRECISION,
    notes       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_body_user_date UNIQUE (user_id, log_date)   -- un registro por día
);
CREATE INDEX IF NOT EXISTS ix_body_logs_user_id ON body_logs (user_id);
CREATE INDEX IF NOT EXISTS ix_body_logs_log_date ON body_logs (log_date);

-- ---------- Pasos (uno por día) ----------
CREATE TABLE IF NOT EXISTS step_logs (
    id        SERIAL PRIMARY KEY,
    user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    log_date  DATE NOT NULL,
    steps     INTEGER NOT NULL CHECK (steps >= 0),
    source    VARCHAR(20) NOT NULL DEFAULT 'manual',   -- sensor | manual
    CONSTRAINT uq_steps_user_date UNIQUE (user_id, log_date)
);
CREATE INDEX IF NOT EXISTS ix_step_logs_user_id ON step_logs (user_id);
CREATE INDEX IF NOT EXISTS ix_step_logs_log_date ON step_logs (log_date);
