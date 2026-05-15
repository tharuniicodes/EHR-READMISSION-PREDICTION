from fastapi import FastAPI, HTTPException, Header, Query, Depends, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
import pandas as pd
import joblib
import json
import sqlite3
import hashlib
import secrets
from pathlib import Path
from datetime import datetime
from app.db import init_app_schema, log_audit, get_setting
from app.routers import auth as auth_router
from app.routers import users as users_router
from app.routers import patients as patients_router
from app.routers import encounters as encounters_router
from app.routers import predictions as predictions_router
from app.routers import history as history_router
from app.routers import alerts as alerts_router
from app.routers import actions as actions_router
from app.routers import admin as admin_router
from app.routers.deps import get_current_user

app = FastAPI(title="EHR Readmission Prediction API")

PROTECTED_HTML = {
    "/dashboard.html": None,
    "/patient.html": {"patient"},
    "/doctor.html": {"doctor"},
    "/admin.html": {"admin"},
    "/customer.html": None,
}


@app.middleware("http")
async def auth_gate(request: Request, call_next):
    if request.method in {"GET", "HEAD"}:
        required_roles = PROTECTED_HTML.get(request.url.path)
        if required_roles is not None:
            try:
                user = get_current_user(
                    authorization=request.headers.get("authorization"),
                    x_auth_token=request.headers.get("x-auth-token"),
                    token=request.query_params.get("token"),
                )
            except HTTPException:
                return RedirectResponse(url="/login.html", status_code=307)
            if required_roles and user["role"] not in required_roles:
                return RedirectResponse(url="/login.html", status_code=307)
    return await call_next(request)

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_DIR = BASE_DIR / "models"
WEB_DIR = BASE_DIR / "web"
DB_PATH = BASE_DIR / "users.db"

MODEL_PATH = MODEL_DIR / "xgb_model.joblib"
FEATURES_PATH = MODEL_DIR / "feature_columns.json"
DEFAULTS_PATH = MODEL_DIR / "feature_defaults.json"
THRESHOLD_PATH = MODEL_DIR / "threshold.json"

model = None
feature_columns = []
feature_defaults = {}
threshold = 0.45

def now_iso() -> str:
    return datetime.utcnow().isoformat()

def ensure_column(conn, table: str, column: str, col_type: str, default: str | None = None):
    cursor = conn.cursor()
    cursor.execute(f"PRAGMA table_info({table})")
    cols = [row[1] for row in cursor.fetchall()]
    if column not in cols:
        if default is None:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
        else:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type} DEFAULT {default}")
        conn.commit()


# Init SQLite DB
def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'customer',
            created_at TEXT,
            last_login TEXT
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS customer_details (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT,
            email TEXT,
            age INTEGER,
            gender TEXT,
            blood_type TEXT,
            phone TEXT,
            blood_pressure INTEGER,
            glucose_level INTEGER,
            bmi REAL,
            insulin REAL,
            cholesterol INTEGER,
            smoking_status TEXT,
            physical_activity TEXT,
            updated_at TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            prediction TEXT NOT NULL,
            risk_score REAL NOT NULL,
            model_confidence REAL NOT NULL,
            details_json TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )''')
        ensure_column(conn, "users", "role", "TEXT", "'customer'")
        ensure_column(conn, "users", "created_at", "TEXT")
        ensure_column(conn, "users", "last_login", "TEXT")
        ensure_column(conn, "customer_details", "blood_type", "TEXT")
        conn.commit()

init_db()
init_app_schema()

# Load ML artifacts globally
try:
    if MODEL_PATH.exists():
        model = joblib.load(MODEL_PATH)
    if FEATURES_PATH.exists():
        with open(FEATURES_PATH, "r") as f:
            feature_columns = json.load(f)
    if DEFAULTS_PATH.exists():
        with open(DEFAULTS_PATH, "r") as f:
            feature_defaults = json.load(f)
    if THRESHOLD_PATH.exists():
        with open(THRESHOLD_PATH, "r") as f:
            threshold = json.load(f).get("threshold", threshold)
except Exception as e:
    print(f"Error loading model artifacts: {e}")

# New JWT + RBAC routers
app.include_router(auth_router.router)
app.include_router(users_router.router)
app.include_router(patients_router.router)
app.include_router(encounters_router.router)
app.include_router(predictions_router.router)
app.include_router(history_router.router)
app.include_router(alerts_router.router)
app.include_router(actions_router.router)
app.include_router(admin_router.router)

class UserAuth(BaseModel):
    username: str
    password: str

class UserSignup(BaseModel):
    username: str
    password: str
    fullName: str | None = None
    email: str | None = None
    role: str | None = None

class UserUpdate(BaseModel):
    fullName: str | None = None
    email: str | None = None
    age: int | None = None
    gender: str | None = None
    bloodType: str | None = None
    phone: str | None = None
    bloodPressure: int | None = None
    glucoseLevel: int | None = None
    bmi: float | None = None
    insulin: float | None = None
    cholesterol: int | None = None
    smokingStatus: str | None = None
    physicalActivity: str | None = None

class AdminUserCreate(BaseModel):
    username: str
    password: str
    role: str = "customer"
    fullName: str | None = None
    email: str | None = None
    age: int | None = None
    gender: str | None = None
    bloodType: str | None = None
    phone: str | None = None
    bloodPressure: int | None = None
    glucoseLevel: int | None = None
    bmi: float | None = None
    insulin: float | None = None
    cholesterol: int | None = None
    smokingStatus: str | None = None
    physicalActivity: str | None = None

class PatientData(BaseModel):
    age: str
    gender: str
    race: str
    change: str
    diabetesMed: str
    time_in_hospital: int
    num_lab_procedures: int
    num_procedures: int
    num_medications: int
    number_outpatient: int
    number_emergency: int
    number_inpatient: int

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def now_iso() -> str:
    return datetime.utcnow().isoformat()

def ensure_column(conn, table: str, column: str, col_type: str, default: str | None = None):
    cursor = conn.cursor()
    cursor.execute(f"PRAGMA table_info({table})")
    cols = [row[1] for row in cursor.fetchall()]
    if column not in cols:
        if default is None:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
        else:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type} DEFAULT {default}")
        conn.commit()

@app.post("/signup")
def signup(user: UserSignup):
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        try:
            role = "customer"
            if user.role == "admin":
                cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'")
                admin_count = cursor.fetchone()[0]
                if admin_count == 0:
                    role = "admin"
            cursor.execute(
                "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                (user.username, hash_password(user.password), role, now_iso())
            )
            user_id = cursor.lastrowid
            cursor.execute(
                """INSERT OR REPLACE INTO customer_details
                   (user_id, full_name, email, updated_at)
                   VALUES (?, ?, ?, ?)""",
                (user_id, user.fullName, user.email, now_iso())
            )
            conn.commit()
            return {"message": "User created successfully"}
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="Username already exists")

@app.post("/login")
def login(user: UserAuth):
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, password_hash, role FROM users WHERE username = ?", (user.username,))
        row = cursor.fetchone()
        if row and row[1] == hash_password(user.password):
            token = secrets.token_hex(32)
            cursor.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, row[0]))
            cursor.execute("UPDATE users SET last_login = ? WHERE id = ?", (now_iso(), row[0]))
            conn.commit()
            return {"token": token, "role": row[2], "userId": row[0]}
        raise HTTPException(status_code=401, detail="Invalid username or password")

def get_user_from_token(authorization: str | None):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized")
    token = authorization.split(" ")[1]
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """SELECT users.id, users.username, users.role, users.created_at, users.last_login
               FROM sessions
               JOIN users ON users.id = sessions.user_id
               WHERE sessions.token = ?""",
            (token,)
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Invalid session token")
        return {
            "id": row[0],
            "username": row[1],
            "role": row[2],
            "created_at": row[3],
            "last_login": row[4],
        }

def require_admin(user):
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")

@app.get("/me")
def me(authorization: str = Header(None)):
    user = get_user_from_token(authorization)
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """SELECT full_name, email, age, gender, blood_type, phone, blood_pressure, glucose_level, bmi,
                      insulin, cholesterol, smoking_status, physical_activity, updated_at
               FROM customer_details WHERE user_id = ?""",
            (user["id"],)
        )
        row = cursor.fetchone()
    details = {
        "fullName": row[0] if row else None,
        "email": row[1] if row else None,
        "age": row[2] if row else None,
        "gender": row[3] if row else None,
        "bloodType": row[4] if row else None,
        "phone": row[5] if row else None,
        "bloodPressure": row[6] if row else None,
        "glucoseLevel": row[7] if row else None,
        "bmi": row[8] if row else None,
        "insulin": row[9] if row else None,
        "cholesterol": row[10] if row else None,
        "smokingStatus": row[11] if row else None,
        "physicalActivity": row[12] if row else None,
        "updatedAt": row[13] if row else None,
    }
    return {"user": user, "details": details}

@app.put("/customer/details")
def update_customer_details(payload: UserUpdate, authorization: str = Header(None)):
    user = get_user_from_token(authorization)
    data = payload.model_dump()
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """INSERT OR IGNORE INTO customer_details (user_id, updated_at)
               VALUES (?, ?)""",
            (user["id"], now_iso())
        )
        cursor.execute(
            """UPDATE customer_details SET
                full_name = COALESCE(?, full_name),
                email = COALESCE(?, email),
                age = COALESCE(?, age),
                gender = COALESCE(?, gender),
                blood_type = COALESCE(?, blood_type),
                phone = COALESCE(?, phone),
                blood_pressure = COALESCE(?, blood_pressure),
                glucose_level = COALESCE(?, glucose_level),
                bmi = COALESCE(?, bmi),
                insulin = COALESCE(?, insulin),
                cholesterol = COALESCE(?, cholesterol),
                smoking_status = COALESCE(?, smoking_status),
                physical_activity = COALESCE(?, physical_activity),
                updated_at = ?
               WHERE user_id = ?""",
            (
                data.get("fullName"),
                data.get("email"),
                data.get("age"),
                data.get("gender"),
                data.get("bloodType"),
                data.get("phone"),
                data.get("bloodPressure"),
                data.get("glucoseLevel"),
                data.get("bmi"),
                data.get("insulin"),
                data.get("cholesterol"),
                data.get("smokingStatus"),
                data.get("physicalActivity"),
                now_iso(),
                user["id"],
            )
        )
        conn.commit()
    return {"message": "Profile updated"}

@app.get("/customer/reports")
def customer_reports(authorization: str = Header(None)):
    user = get_user_from_token(authorization)
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """SELECT id, created_at, prediction, risk_score, model_confidence, details_json
               FROM reports WHERE user_id = ? ORDER BY created_at DESC""",
            (user["id"],)
        )
        rows = cursor.fetchall()
    reports = []
    for r in rows:
        reports.append({
            "id": r[0],
            "createdAt": r[1],
            "prediction": r[2],
            "riskScore": r[3],
            "modelConfidence": r[4],
            "details": json.loads(r[5]) if r[5] else None,
        })
    return {"reports": reports}

@app.get("/admin/users")
def admin_list_users(authorization: str = Header(None), q: str | None = Query(None)):
    user = get_user_from_token(authorization)
    require_admin(user)
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        if q:
            cursor.execute(
                """SELECT id, username, role, created_at, last_login
                   FROM users WHERE username LIKE ? ORDER BY created_at DESC""",
                (f"%{q}%",)
            )
        else:
            cursor.execute(
                "SELECT id, username, role, created_at, last_login FROM users ORDER BY created_at DESC"
            )
        rows = cursor.fetchall()
    return {
        "users": [
            {
                "id": r[0],
                "username": r[1],
                "role": r[2],
                "createdAt": r[3],
                "lastLogin": r[4],
            }
            for r in rows
        ]
    }

@app.post("/admin/users")
def admin_create_user(payload: AdminUserCreate, authorization: str = Header(None)):
    user = get_user_from_token(authorization)
    require_admin(user)
    role = payload.role if payload.role in {"admin", "customer"} else "customer"
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                (payload.username, hash_password(payload.password), role, now_iso())
            )
            user_id = cursor.lastrowid
            cursor.execute(
            """INSERT OR REPLACE INTO customer_details
                   (user_id, full_name, email, age, gender, blood_type, phone, blood_pressure, glucose_level,
                    bmi, insulin, cholesterol, smoking_status, physical_activity, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                user_id,
                payload.fullName,
                payload.email,
                payload.age,
                payload.gender,
                payload.bloodType,
                payload.phone,
                payload.bloodPressure,
                payload.glucoseLevel,
                payload.bmi,
                payload.insulin,
                payload.cholesterol,
                payload.smokingStatus,
                payload.physicalActivity,
                now_iso(),
            )
        )
            conn.commit()
            return {"message": "User created", "userId": user_id}
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=400, detail="Username already exists")

@app.get("/admin/users/{user_id}")
def admin_get_user(user_id: int, authorization: str = Header(None)):
    user = get_user_from_token(authorization)
    require_admin(user)
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username, role, created_at, last_login FROM users WHERE id = ?", (user_id,))
        u = cursor.fetchone()
        if not u:
            raise HTTPException(status_code=404, detail="User not found")
        cursor.execute(
            """SELECT full_name, email, age, gender, blood_type, phone, blood_pressure, glucose_level, bmi,
                      insulin, cholesterol, smoking_status, physical_activity, updated_at
               FROM customer_details WHERE user_id = ?""",
            (user_id,)
        )
        d = cursor.fetchone()
    details = {
        "fullName": d[0] if d else None,
        "email": d[1] if d else None,
        "age": d[2] if d else None,
        "gender": d[3] if d else None,
        "bloodType": d[4] if d else None,
        "phone": d[5] if d else None,
        "bloodPressure": d[6] if d else None,
        "glucoseLevel": d[7] if d else None,
        "bmi": d[8] if d else None,
        "insulin": d[9] if d else None,
        "cholesterol": d[10] if d else None,
        "smokingStatus": d[11] if d else None,
        "physicalActivity": d[12] if d else None,
        "updatedAt": d[13] if d else None,
    }
    return {
        "user": {
            "id": u[0],
            "username": u[1],
            "role": u[2],
            "createdAt": u[3],
            "lastLogin": u[4],
        },
        "details": details,
    }

@app.put("/admin/users/{user_id}")
def admin_update_user(user_id: int, payload: UserUpdate, authorization: str = Header(None)):
    user = get_user_from_token(authorization)
    require_admin(user)
    data = payload.model_dump()
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE id = ?", (user_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="User not found")
        cursor.execute(
            """INSERT OR IGNORE INTO customer_details (user_id, updated_at)
               VALUES (?, ?)""",
            (user_id, now_iso())
        )
        cursor.execute(
            """UPDATE customer_details SET
                full_name = COALESCE(?, full_name),
                email = COALESCE(?, email),
                age = COALESCE(?, age),
                gender = COALESCE(?, gender),
                blood_type = COALESCE(?, blood_type),
                phone = COALESCE(?, phone),
                blood_pressure = COALESCE(?, blood_pressure),
                glucose_level = COALESCE(?, glucose_level),
                bmi = COALESCE(?, bmi),
                insulin = COALESCE(?, insulin),
                cholesterol = COALESCE(?, cholesterol),
                smoking_status = COALESCE(?, smoking_status),
                physical_activity = COALESCE(?, physical_activity),
                updated_at = ?
               WHERE user_id = ?""",
            (
                data.get("fullName"),
                data.get("email"),
                data.get("age"),
                data.get("gender"),
                data.get("bloodType"),
                data.get("phone"),
                data.get("bloodPressure"),
                data.get("glucoseLevel"),
                data.get("bmi"),
                data.get("insulin"),
                data.get("cholesterol"),
                data.get("smokingStatus"),
                data.get("physicalActivity"),
                now_iso(),
                user_id,
            )
        )
        conn.commit()
    return {"message": "User updated"}

@app.delete("/admin/users/{user_id}")
def admin_delete_user(user_id: int, authorization: str = Header(None)):
    user = get_user_from_token(authorization)
    require_admin(user)
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM reports WHERE user_id = ?", (user_id,))
        cursor.execute("DELETE FROM customer_details WHERE user_id = ?", (user_id,))
        cursor.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
    return {"message": "User deleted"}

@app.get("/admin/reports")
def admin_reports(authorization: str = Header(None), user_id: int | None = Query(None)):
    user = get_user_from_token(authorization)
    require_admin(user)
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        if user_id:
            cursor.execute(
                """SELECT id, user_id, created_at, prediction, risk_score, model_confidence, details_json
                   FROM reports WHERE user_id = ? ORDER BY created_at DESC""",
                (user_id,)
            )
        else:
            cursor.execute(
                """SELECT id, user_id, created_at, prediction, risk_score, model_confidence, details_json
                   FROM reports ORDER BY created_at DESC"""
            )
        rows = cursor.fetchall()
    reports = []
    for r in rows:
        reports.append({
            "id": r[0],
            "userId": r[1],
            "createdAt": r[2],
            "prediction": r[3],
            "riskScore": r[4],
            "modelConfidence": r[5],
            "details": json.loads(r[6]) if r[6] else None,
        })
    return {"reports": reports}

def sanitize_columns(columns):
    return (
        columns.astype(str)
        .str.replace("[", "(", regex=False)
        .str.replace("]", ")", regex=False)
        .str.replace("<", "lt", regex=False)
    )

def convert_age_to_numeric(age_value):
    if isinstance(age_value, str) and "-" in age_value:
        age_clean = age_value.replace("[", "").replace(")", "")
        parts = age_clean.split("-")
        return (int(parts[0]) + int(parts[1])) / 2
    try:
        return float(age_value)
    except Exception:
        return 0.0

@app.post("/predict_legacy")
def predict_readmission(data: PatientData, user=Depends(get_current_user)):
    if (get_setting("model_enabled", "1") or "1") != "1":
        raise HTTPException(status_code=503, detail="Prediction model is disabled by admin")

    if model is None:
        return {"error": "Model not loaded"}
        
    row = dict(feature_defaults)
    row.update(data.model_dump())

    df_input = pd.DataFrame([row])

    # Feature engineering
    df_input["age"] = df_input["age"].apply(convert_age_to_numeric)
    df_input["total_visits"] = (
        df_input["number_outpatient"]
        + df_input["number_emergency"]
        + df_input["number_inpatient"]
    )
    df_input["total_procedures"] = df_input["num_lab_procedures"] + df_input["num_procedures"]
    df_input["med_changed"] = df_input["change"].apply(lambda x: 1 if x == "Ch" else 0)

    X_input = pd.get_dummies(df_input, drop_first=True)
    X_input.columns = sanitize_columns(X_input.columns)
    X_input = X_input.reindex(columns=feature_columns, fill_value=0)

    prob = float(model.predict_proba(X_input)[:, 1][0])
    risk = "High" if prob >= threshold else "Low"

    # Feature importances
    importances = pd.DataFrame({
        "feature": feature_columns,
        "importance": model.feature_importances_
    })
    
    patient_vec = X_input.iloc[0]
    contrib = importances.copy()
    contrib["value"] = [float(patient_vec.get(f, 0)) for f in contrib["feature"]]
    contrib["score"] = contrib["importance"] * contrib["value"]
    top_reasons = contrib[contrib["score"] > 0].sort_values("score", ascending=False).head(5)
    
    reasons_list = top_reasons[["feature", "value", "importance"]].to_dict(orient="records")

    result = {
        "risk": risk,
        "probability": prob,
        "threshold": threshold,
        "top_reasons": reasons_list
    }
    risk_factors = []
    if reasons_list:
        risk_factors = [r["feature"].replace("_", " ") for r in reasons_list]
    recommendations = []
    if data.change == "Ch":
        recommendations.append("Review medication changes and adherence.")
    if data.number_emergency > 0:
        recommendations.append("Consider follow-up to reduce emergency visits.")
    if not recommendations:
        recommendations.append("Maintain current care plan and monitor routinely.")

    details_json = json.dumps({
        "riskFactors": risk_factors,
        "recommendations": recommendations,
        "severity": "High" if risk == "High" else "Low"
    })

    patient_id = None
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """INSERT INTO reports (user_id, created_at, prediction, risk_score, model_confidence, details_json)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                user["id"],
                now_iso(),
                "Readmitted" if risk == "High" else "Not Readmitted",
                round(prob * 100, 2),
                round(prob, 4),
                details_json,
            )
        )
        # Also store in patient_history so the patient dashboard can show a risk timeline
        cursor.execute("SELECT id FROM patients WHERE user_id = ?", (user["id"],))
        prow = cursor.fetchone()
        if prow:
            patient_id = prow[0]
            cursor.execute(
                """INSERT INTO patient_history
                   (patient_id, admission_date, discharge_date, diagnosis, prediction_risk, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    patient_id,
                    None,
                    None,
                    "Prediction",
                    round(prob * 100, 2),
                    now_iso(),
                ),
            )
        conn.commit()

    log_audit(
        action="prediction_run_legacy",
        actor_user_id=user["id"],
        target_type="patient",
        target_id=patient_id,
        details={
            "probability": round(prob, 4),
            "risk": risk,
            "threshold": threshold,
        },
    )

    return result

# Create web dir if not exists
WEB_DIR.mkdir(parents=True, exist_ok=True)

# Mount frontend to serve static files (index.html, JS, CSS)
app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
