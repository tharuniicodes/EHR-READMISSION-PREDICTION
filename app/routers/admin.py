from __future__ import annotations

from datetime import datetime, timezone
import csv
import io
import json
from pathlib import Path
import sys

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
import joblib

from app.db import get_conn, get_setting, set_setting, log_audit
from app.routers.deps import get_current_user, require_roles
import app.ml as ml_module

router = APIRouter(tags=["admin"])

BASE_DIR = Path(__file__).resolve().parent.parent.parent
MODEL_DIR = BASE_DIR / "models"
WEB_DIR = BASE_DIR / "web"
THRESHOLD_PATH = MODEL_DIR / "threshold.json"
METRICS_PATH = WEB_DIR / "metrics.json"

APP_BOOT_UTC = datetime.now(timezone.utc)


class ModelConfigUpdate(BaseModel):
    activeModel: str | None = None
    modelEnabled: bool | None = None
    predictionThreshold: float | None = None


class SystemSettingsUpdate(BaseModel):
    highRiskThreshold: float | None = None
    sessionTimeoutMinutes: int | None = None
    maintenanceMode: bool | None = None


def _reload_runtime_model(model_filename: str):
    model_path = MODEL_DIR / model_filename
    if not model_path.exists():
        raise HTTPException(status_code=404, detail="Model file not found")
    loaded = joblib.load(model_path)
    ml_module.model = loaded
    main_module = sys.modules.get("app.main")
    if main_module is not None and hasattr(main_module, "model"):
        setattr(main_module, "model", loaded)


def _read_threshold(default: float = 0.45) -> float:
    if not THRESHOLD_PATH.exists():
        return default
    try:
        data = json.loads(THRESHOLD_PATH.read_text())
        return float(data.get("threshold", default))
    except Exception:
        return default


def _write_threshold(value: float):
    THRESHOLD_PATH.write_text(json.dumps({"threshold": value}))
    ml_module.threshold = value
    main_module = sys.modules.get("app.main")
    if main_module is not None and hasattr(main_module, "threshold"):
        setattr(main_module, "threshold", value)


@router.get("/admin/overview")
def admin_overview(user=Depends(get_current_user)):
    require_roles(user, {"admin"})

    high_risk_threshold = float(get_setting("high_risk_threshold", "75") or 75)
    active_model = get_setting("active_model", "xgb_model.joblib") or "xgb_model.joblib"
    model_enabled = (get_setting("model_enabled", "1") or "1") == "1"

    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM users")
        total_users = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE role = 'doctor' AND is_active = 1 AND is_approved = 1")
        active_doctors = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE is_approved = 0")
        pending_approvals = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE is_active = 0")
        deactivated_users = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM patients")
        total_patients = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM sessions")
        active_sessions = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM patient_history WHERE date(created_at) = date('now')")
        predictions_today = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM patient_history WHERE julianday(created_at) >= julianday('now') - 7")
        predictions_week = cur.fetchone()[0]
        cur.execute(
            """SELECT COUNT(*) FROM (
                   SELECT ph.patient_id, ph.prediction_risk
                   FROM patient_history ph
                   INNER JOIN (
                       SELECT patient_id, MAX(created_at) AS latest_created
                       FROM patient_history
                       GROUP BY patient_id
                   ) latest
                     ON latest.patient_id = ph.patient_id
                    AND latest.latest_created = ph.created_at
                   WHERE ph.prediction_risk >= ?
               )""",
            (high_risk_threshold,),
        )
        high_risk_patients = cur.fetchone()[0]

    uptime_seconds = int((datetime.now(timezone.utc) - APP_BOOT_UTC).total_seconds())
    health = "healthy" if model_enabled and (MODEL_DIR / active_model).exists() else "degraded"

    return {
        "totals": {
            "users": total_users,
            "patients": total_patients,
            "activeDoctors": active_doctors,
            "activeSessions": active_sessions,
            "pendingApprovals": pending_approvals,
            "deactivatedUsers": deactivated_users,
        },
        "predictions": {
            "today": predictions_today,
            "week": predictions_week,
            "highRiskPatients": high_risk_patients,
            "highRiskThreshold": high_risk_threshold,
        },
        "system": {
            "uptimeSeconds": uptime_seconds,
            "apiHealth": health,
            "modelEnabled": model_enabled,
            "activeModel": active_model,
        },
    }


@router.get("/admin/model")
def admin_model_info(user=Depends(get_current_user)):
    require_roles(user, {"admin"})
    available_models = sorted({p.name for p in MODEL_DIR.glob("*.joblib")} | {p.name for p in MODEL_DIR.glob("*.pkl")})
    active_model = get_setting("active_model", "xgb_model.joblib") or "xgb_model.joblib"
    model_enabled = (get_setting("model_enabled", "1") or "1") == "1"
    threshold = _read_threshold()
    metrics = None
    if METRICS_PATH.exists():
        try:
            metrics = json.loads(METRICS_PATH.read_text())
        except Exception:
            metrics = None
    return {
        "activeModel": active_model,
        "modelEnabled": model_enabled,
        "predictionThreshold": threshold,
        "availableModels": available_models,
        "metrics": metrics,
    }


@router.put("/admin/model/config")
def update_model_config(payload: ModelConfigUpdate, user=Depends(get_current_user)):
    require_roles(user, {"admin"})

    details: dict[str, object] = {}
    if payload.activeModel is not None:
        available = {p.name for p in MODEL_DIR.glob("*.joblib")} | {p.name for p in MODEL_DIR.glob("*.pkl")}
        if payload.activeModel not in available:
            raise HTTPException(status_code=400, detail="Requested model is not available")
        _reload_runtime_model(payload.activeModel)
        set_setting("active_model", payload.activeModel)
        details["activeModel"] = payload.activeModel
    if payload.modelEnabled is not None:
        set_setting("model_enabled", "1" if payload.modelEnabled else "0")
        details["modelEnabled"] = payload.modelEnabled
    if payload.predictionThreshold is not None:
        if payload.predictionThreshold < 0 or payload.predictionThreshold > 1:
            raise HTTPException(status_code=400, detail="predictionThreshold must be between 0 and 1")
        _write_threshold(float(payload.predictionThreshold))
        details["predictionThreshold"] = float(payload.predictionThreshold)

    if not details:
        raise HTTPException(status_code=400, detail="No config fields provided")

    log_audit(
        action="admin_model_config_update",
        actor_user_id=user["id"],
        target_type="model",
        details=details,
    )
    return {"message": "Model config updated", "details": details}


@router.get("/admin/settings")
def admin_settings(user=Depends(get_current_user)):
    require_roles(user, {"admin"})
    return {
        "highRiskThreshold": float(get_setting("high_risk_threshold", "75") or 75),
        "sessionTimeoutMinutes": int(get_setting("session_timeout_minutes", "1440") or 1440),
        "maintenanceMode": (get_setting("maintenance_mode", "0") or "0") == "1",
    }


@router.put("/admin/settings")
def update_admin_settings(payload: SystemSettingsUpdate, user=Depends(get_current_user)):
    require_roles(user, {"admin"})
    details: dict[str, object] = {}
    if payload.highRiskThreshold is not None:
        if payload.highRiskThreshold < 0 or payload.highRiskThreshold > 100:
            raise HTTPException(status_code=400, detail="highRiskThreshold must be between 0 and 100")
        set_setting("high_risk_threshold", str(float(payload.highRiskThreshold)))
        details["highRiskThreshold"] = float(payload.highRiskThreshold)
    if payload.sessionTimeoutMinutes is not None:
        if payload.sessionTimeoutMinutes < 5:
            raise HTTPException(status_code=400, detail="sessionTimeoutMinutes must be at least 5")
        set_setting("session_timeout_minutes", str(int(payload.sessionTimeoutMinutes)))
        details["sessionTimeoutMinutes"] = int(payload.sessionTimeoutMinutes)
    if payload.maintenanceMode is not None:
        set_setting("maintenance_mode", "1" if payload.maintenanceMode else "0")
        details["maintenanceMode"] = bool(payload.maintenanceMode)
    if not details:
        raise HTTPException(status_code=400, detail="No settings provided")
    log_audit(
        action="admin_settings_update",
        actor_user_id=user["id"],
        target_type="system_settings",
        details=details,
    )
    return {"message": "Settings updated", "details": details}


@router.get("/admin/audit-logs")
def admin_audit_logs(
    limit: int = Query(100, ge=1, le=500),
    action: str | None = Query(None),
    status: str | None = Query(None),
    actor_role: str | None = Query(None),
    user=Depends(get_current_user),
):
    require_roles(user, {"admin"})
    with get_conn() as conn:
        cur = conn.cursor()
        query = (
            """SELECT a.id, a.actor_user_id, a.action, a.target_type, a.target_id, a.details_json,
                      a.ip_address, a.status, a.created_at, u.full_name, u.email, u.role
               FROM audit_logs a
               LEFT JOIN users u ON u.id = a.actor_user_id"""
        )
        clauses = []
        params: list[object] = []
        if action:
            clauses.append("a.action = ?")
            params.append(action)
        if status:
            clauses.append("a.status = ?")
            params.append(status)
        if actor_role:
            clauses.append("u.role = ?")
            params.append(actor_role)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY a.created_at DESC LIMIT ?"
        params.append(limit)
        cur.execute(query, params)
        rows = cur.fetchall()
    logs = []
    for row in rows:
        details = None
        if row[5]:
            try:
                details = json.loads(row[5])
            except Exception:
                details = {"raw": row[5]}
        logs.append(
            {
                "id": row[0],
                "actorUserId": row[1],
                "action": row[2],
                "targetType": row[3],
                "targetId": row[4],
                "details": details,
                "ipAddress": row[6],
                "status": row[7],
                "createdAt": row[8],
                "actor": {
                    "fullName": row[9],
                    "email": row[10],
                    "role": row[11],
                },
            }
        )
    return {"logs": logs}


def _fetch_patient_records(q: str | None = None, flagged_only: bool = False):
    with get_conn() as conn:
        cur = conn.cursor()
        query = (
            """SELECT p.id, p.user_id, u.full_name, u.email, p.age, p.gender, p.race, p.created_at,
                      (SELECT prediction_risk FROM patient_history ph WHERE ph.patient_id = p.id ORDER BY ph.created_at DESC LIMIT 1) AS latest_risk,
                      (SELECT created_at FROM patient_history ph WHERE ph.patient_id = p.id ORDER BY ph.created_at DESC LIMIT 1) AS latest_risk_at
               FROM patients p
               JOIN users u ON u.id = p.user_id"""
        )
        clauses = []
        params: list[object] = []
        if q:
            clauses.append("(u.full_name LIKE ? OR u.email LIKE ?)")
            params.append(f"%{q}%")
            params.append(f"%{q}%")
        if flagged_only:
            clauses.append("(p.age IS NULL OR p.age < 0 OR p.age > 120 OR p.gender IS NULL OR p.gender = '' OR p.race IS NULL OR p.race = '')")
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY p.created_at DESC"
        cur.execute(query, params)
        rows = cur.fetchall()
    records = []
    for row in rows:
        is_flagged = (
            row[4] is None
            or row[4] < 0
            or row[4] > 120
            or row[5] is None
            or row[5] == ""
            or row[6] is None
            or row[6] == ""
        )
        records.append(
            {
                "patientId": row[0],
                "userId": row[1],
                "fullName": row[2],
                "email": row[3],
                "age": row[4],
                "gender": row[5],
                "race": row[6],
                "createdAt": row[7],
                "latestRisk": row[8],
                "latestRiskAt": row[9],
                "isFlagged": is_flagged,
            }
        )
    return records


@router.get("/admin/patient-records")
def admin_patient_records(
    q: str | None = Query(None),
    flagged_only: bool = Query(False),
    user=Depends(get_current_user),
):
    require_roles(user, {"admin"})
    records = _fetch_patient_records(q=q, flagged_only=flagged_only)
    return {"records": records}


@router.get("/admin/patient-records/export.csv")
def export_patient_records_csv(
    q: str | None = Query(None),
    flagged_only: bool = Query(False),
    user=Depends(get_current_user),
):
    require_roles(user, {"admin"})
    records = _fetch_patient_records(q=q, flagged_only=flagged_only)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "patient_id",
            "user_id",
            "full_name",
            "email",
            "age",
            "gender",
            "race",
            "created_at",
            "latest_risk",
            "latest_risk_at",
            "is_flagged",
        ]
    )
    for rec in records:
        writer.writerow(
            [
                rec["patientId"],
                rec["userId"],
                rec["fullName"],
                rec["email"],
                rec["age"],
                rec["gender"],
                rec["race"],
                rec["createdAt"],
                rec["latestRisk"],
                rec["latestRiskAt"],
                rec["isFlagged"],
            ]
        )
    return PlainTextResponse(content=output.getvalue(), media_type="text/csv")


@router.delete("/admin/patient-records/{patient_id}")
def delete_patient_record(patient_id: int, user=Depends(get_current_user)):
    require_roles(user, {"admin"})
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM patients WHERE id = ?", (patient_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Patient not found")
        cur.execute("DELETE FROM doctor_patients WHERE patient_id = ?", (patient_id,))
        cur.execute("DELETE FROM alerts WHERE patient_id = ?", (patient_id,))
        cur.execute("DELETE FROM appointments WHERE patient_id = ?", (patient_id,))
        cur.execute("DELETE FROM notifications WHERE patient_id = ?", (patient_id,))
        cur.execute("DELETE FROM predictions WHERE patient_id = ?", (patient_id,))
        cur.execute("DELETE FROM encounters WHERE patient_id = ?", (patient_id,))
        cur.execute("DELETE FROM patient_history WHERE patient_id = ?", (patient_id,))
        cur.execute("DELETE FROM patients WHERE id = ?", (patient_id,))
        conn.commit()
    log_audit(
        action="admin_patient_record_delete",
        actor_user_id=user["id"],
        target_type="patient",
        target_id=patient_id,
    )
    return {"message": "Patient record deleted"}
