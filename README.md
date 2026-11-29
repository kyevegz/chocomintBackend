# 🌿 Chocomint: app para llevar tu dieta

App Android (Kotlin + Jetpack Compose) con backend en Python (FastAPI) desplegado en Render y base de datos Postgres en Neon.

```
┌──────────────────┐   HTTPS + JWT   ┌──────────────────────┐   SQL   ┌──────────────┐
│ App Android      │ ──────────────▶ │ FastAPI en Render    │ ──────▶ │ Postgres     │
│ Kotlin + Compose │ ◀────────────── │ (Python)             │         │ en Neon      │
└──────────────────┘      JSON       └──────────┬───────────┘         └──────────────┘
   cámara, PDF,                                 │ API REST
   sensor de pasos                              ▼
                                      Claude (o Gemini): fotos y PDF
```

## Qué hace

| Función | Dónde |
|---|---|
| Registro e inicio de sesión (correo + contraseña, JWT) | Login |
| Registrar comida **a mano**: gramos × kcal por 100 g, con cálculo automático | Botón "Agregar comida" |
| Registrar comida **con foto**: la IA propone nombre, ingredientes, gramos, kcal y macros; tú lo editas | Botón 📷 |
| Lee etiquetas: si la foto es de un producto, usa las kcal por 100 g y lo puede guardar en "Mis productos" | Agregar comida |
| **Diario** por día: foto o "Sin foto", ingredientes, kcal, origen (IA, Manual o Menú) y filtro "Solo con foto" | Diario |
| **Subir el PDF de la dieta** para armar el menú semanal, con kcal estimadas por comida, por día y por semana | Menú |
| Déficit **planeado** (gasto − menú) y **real** (gasto − lo que registraste) | Menú / Inicio |
| **Repetir semana** (1 a 4 semanas siguientes) y cambiar la fecha de inicio | Menú |
| "Ya lo comí": pasa una comida del menú al diario | Menú / Inicio |
| **Agua** (+250, +500, otra cantidad, deshacer) con meta | Inicio |
| **Peso y medidas** con gráfica | Progreso |
| **Modo sensible**: oculta peso y medidas en toda la app | Progreso (👁) / Perfil |
| **Contador de pasos** con el sensor del celular (o a mano) y las kcal quemadas, con su aclaración | Inicio |

## Cómo se calculan las cosas (todas son estimaciones)

- **Metabolismo basal (BMR)**, fórmula Mifflin-St Jeor: `10·peso + 6.25·estatura − 5·edad + 5` (hombre) o `− 161` (mujer).
- **Gasto del día** = BMR × factor de actividad (1.2 por defecto, sedentaria) + kcal de los pasos.
- **Pasos** (caminata normal ~4.8 km/h en terreno plano):
  - zancada ≈ estatura × 0.415
  - distancia = pasos × zancada; tiempo = distancia ÷ 4.8 km/h
  - kcal = (MET 3.5 − 1) × peso (kg) × horas. Se resta 1 MET porque el gasto en reposo ya está en el BMR, así no se cuenta dos veces.
  - Ejemplo: 10 000 pasos, 165 cm y 70 kg ≈ 6.9 km, 86 min y **≈ 250 kcal**.
- **Déficit** = gasto − kcal comidas. Semanal = suma de los días hasta hoy. 7700 kcal ≈ 1 kg (aproximación muy general).
- El PDF de ejemplo **no trae calorías**. La IA las estima: en los rangos ("2 a 3 tacos") usa el punto medio, y lo de "puedes agregar…" no lo suma. Puedes tocar cualquier comida del menú para corregir sus kcal.

---

## 1. Base de datos en Neon

1. Entra a <https://neon.tech> y crea un proyecto (región cerca de tu servidor de Render, por ejemplo *US East (Ohio)*).
2. Copia el **connection string**, que se ve así:
   `postgresql://usuario:password@ep-xxxx.us-east-2.aws.neon.tech/neondb?sslmode=require`
3. Listo. Las tablas se crean solas la primera vez que arranca el backend.

## 2. Backend en Render

1. Sube la carpeta `chocomint` a un repositorio de GitHub. **No subas el `.env`**; ya está en `.gitignore`.
2. En <https://render.com>: **New → Blueprint**, elige tu repo. Render lee `render.yaml`.
   (O hazlo a mano: **New → Web Service** con estos valores.)
   - Root directory: `backend`
   - Build: `pip install -r requirements.txt`
   - Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
3. En **Environment** pon:
   | Variable | Valor |
   |---|---|
   | `DATABASE_URL` | el de Neon |
   | `JWT_SECRET` | un texto largo al azar (el Blueprint lo genera) |
   | `AI_PROVIDER` | `claude` o `gemini` |
   | `ANTHROPIC_API_KEY` | tu key de Claude |
   | `GEMINI_API_KEY` | tu key de Gemini (opcional, para cambiar de IA) |
   | `PYTHON_VERSION` | `3.12.7` |
4. Cuando termine, abre `https://TU-SERVICIO.onrender.com/docs`. Ahí está Swagger para probar todo (registro, login con el botón **Authorize**, etc.). Te sirve mucho para la presentación.

> ⚠️ En el plan gratis, Render "duerme" el servidor tras 15 min sin uso; la primera petición tarda ~1 min. Antes de presentar, abre `/health` en el navegador para despertarlo.

### Probar el backend en tu compu (opcional)

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env    # y llena tus datos
uvicorn app.main:app --reload
# abre http://localhost:8000/docs
```

## 3. App Android

1. Abre la carpeta `android` en **Android Studio** (la versión más reciente). Deja que sincronice Gradle; la primera vez descarga las librerías.
2. En `android/gradle.properties` cambia la URL por la de tu Render (termina en `/`):
   ```
   API_BASE_URL=https://TU-SERVICIO.onrender.com/
   ```
   Para usar el backend en tu compu con el emulador: `API_BASE_URL=http://10.0.2.2:8000/`
3. Corre la app en tu celular (Android 8 o superior) o en un emulador.
   - Los **pasos** necesitan un celular real con sensor. En el emulador captúralos a mano.
   - La primera vez, acepta el permiso de "Actividad física".

Si Android Studio sugiere actualizar Android Gradle Plugin o librerías, puedes aceptar.

---

## Estructura

```
chocomint/
├── render.yaml                 # despliegue en Render
├── backend/
│   ├── requirements.txt
│   ├── .env.example
│   └── app/
│       ├── main.py             # arranca FastAPI y crea tablas
│       ├── config.py           # variables de entorno
│       ├── database.py         # conexión a Neon
│       ├── models.py           # tablas (SQLAlchemy)
│       ├── schemas.py          # lo que entra y sale de la API (Pydantic)
│       ├── security.py         # contraseñas (bcrypt) y JWT
│       ├── services/
│       │   ├── calc.py         # fórmulas: BMR, pasos, déficit
│       │   ├── energy.py       # resúmenes por día
│       │   └── ai.py           # Claude / Gemini (foto y PDF)
│       └── routers/            # auth, profile, foods, logs, photos, plans, tracking
└── android/
    └── app/src/main/java/com/chocomint/dieta/
        ├── MainActivity.kt     # navegación y barra inferior
        ├── data/               # Retrofit (API), modelos, sesión, sensor de pasos
        ├── ui/theme/           # paleta chocomint
        ├── ui/components/      # tarjetas, campos, selector de fecha…
        └── ui/screens/         # Login, Inicio, Diario, Agregar comida, Menú, Progreso, Perfil
```

### Tablas

`users` · `profiles` · `foods` (mis productos, kcal/100 g) · `food_logs` (diario) · `photos` · `meal_plan_weeks` · `meal_plan_items` · `water_logs` · `body_logs` · `step_logs`

### Paleta

| Color | Uso |
|---|---|
| `#99F9BF` Mint | contenedores principales, FAB de foto, indicador de pestaña |
| `#B6FFD3` Mint claro | barras, tarjeta de agua, fondos suaves |
| `#B7CBBF` Salvia | bordes, tarjeta del menú, divisores |
| `#AD4E47` Choco | botones principales, títulos, superávit |
| `#F99F99` Coral | "Sin foto", exceso de calorías, puntos de la gráfica |

## Limitaciones conocidas

- El contador de pasos usa el sensor del teléfono: cuenta aunque la app esté cerrada, pero hay que abrirla al menos una vez al día para separar los pasos de cada día. Siempre puedes editarlos a mano.
- Las fotos se guardan en Neon (comprimidas a ~150 KB). El plan gratis de 0.5 GB alcanza para miles de fotos.
- Las estimaciones de la IA pueden fallar; por eso todo es editable antes de guardar.
- Las tablas se crean con `create_all`. Si cambias modelos después de tener datos, usa Alembic o borra y recrea las tablas.
