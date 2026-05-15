from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.db import get_conn, now_iso, log_audit, get_setting
from app.routers.deps import get_current_user, doctor_has_assignments
from app.ml import predict_from_encounter

router = APIRouter(tags=["predictions"])


class PredictRequest(BaseModel):
    patientId: int | None = None
    timeInHospital: int | None = None
    numProcedures: int | None = None
    numMedications: int | None = None
    emergencyVisits: int | None = None
    inpatientVisits: int | None = None
    outpatientVisits: int | None = None
    admissionDate: str | None = None
    dischargeDate: str | None = None
    diagnosis: str | None = None


def _resolve_patient(user, patient_id: int | None):
    with get_conn() as conn:
        cur = conn.cursor()
        if user["role"] == "patient":
            cur.execute("SELECT id, age, gender, race, user_id FROM patients WHERE user_id = ?", (user["id"],))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Patient profile not found")
            return row
        if patient_id is None:
            raise HTTPException(status_code=400, detail="patientId required")
        cur.execute("SELECT id, age, gender, race, user_id FROM patients WHERE id = ?", (patient_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Patient not found")
        # Doctors can access all patients for demo purposes
        return row


@router.post("/predict")
def create_prediction(payload: PredictRequest, user=Depends(get_current_user)):
    if user["role"] not in {"admin", "doctor", "patient"}:
        raise HTTPException(status_code=403, detail="Forbidden")
    if (get_setting("model_enabled", "1") or "1") != "1":
        raise HTTPException(status_code=503, detail="Prediction model is disabled by admin")

    patient_row = _resolve_patient(user, payload.patientId)
    patient_id = patient_row[0]
    patient = {"age": patient_row[1], "gender": patient_row[2], "race": patient_row[3]}

    encounter = {
        "timeInHospital": payload.timeInHospital,
        "numProcedures": payload.numProcedures,
        "numMedications": payload.numMedications,
        "emergencyVisits": payload.emergencyVisits,
        "inpatientVisits": payload.inpatientVisits,
        "outpatientVisits": payload.outpatientVisits,
    }

    prob, _, _ = predict_from_encounter(patient, encounter)
    if prob >= 0.66:
        risk_level = "High"
    elif prob >= 0.33:
        risk_level = "Medium"
    else:
        risk_level = "Low"

    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT prediction_risk, created_at FROM patient_history WHERE patient_id = ? ORDER BY created_at DESC LIMIT 1",
            (patient_id,),
        )
        prev = cur.fetchone()
        prev_risk = prev[0] if prev else None
        prev_date = prev[1] if prev else None
        cur.execute(
            """INSERT INTO encounters
               (patient_id, time_in_hospital, num_procedures, num_medications, emergency_visits,
                inpatient_visits, outpatient_visits, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                patient_id,
                payload.timeInHospital,
                payload.numProcedures,
                payload.numMedications,
                payload.emergencyVisits,
                payload.inpatientVisits,
                payload.outpatientVisits,
                now_iso(),
            ),
        )
        encounter_id = cur.lastrowid
        cur.execute(
            """INSERT INTO predictions
               (patient_id, encounter_id, probability, risk_level, model_used, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (patient_id, encounter_id, prob, risk_level, "xgb_model", now_iso()),
        )
        cur.execute(
            """INSERT INTO patient_history
               (patient_id, admission_date, discharge_date, diagnosis, prediction_risk, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                patient_id,
                payload.admissionDate,
                payload.dischargeDate,
                payload.diagnosis,
                round(prob * 100, 2),
                now_iso(),
            ),
        )
        # Alert: high risk
        if prob * 100 > 75:
            cur.execute(
                """INSERT INTO alerts (patient_id, type, message, severity, is_read, created_at)
                   VALUES (?, ?, ?, ?, 0, ?)""",
                (patient_id, "HIGH_RISK", "Patient at high risk of readmission", "high", now_iso()),
            )
        # Alert: medication review (risk increased)
        if prev_risk is not None and (prob * 100) > prev_risk:
            cur.execute(
                """INSERT INTO alerts (patient_id, type, message, severity, is_read, created_at)
                   VALUES (?, ?, ?, ?, 0, ?)""",
                (patient_id, "MEDICATION_CHANGE", "Medication review recommended", "medium", now_iso()),
            )
        # Alert: follow-up if last visit >30 days
        if prev_date is not None:
            cur.execute("SELECT julianday(?) - julianday(?)", (now_iso(), prev_date))
            diff = cur.fetchone()[0]
            if diff and diff > 30:
                cur.execute(
                    """INSERT INTO alerts (patient_id, type, message, severity, is_read, created_at)
                       VALUES (?, ?, ?, ?, 0, ?)""",
                    (patient_id, "FOLLOW_UP", "Follow-up required", "low", now_iso()),
                )
        conn.commit()

    log_audit(
        action="prediction_run",
        actor_user_id=user["id"],
        target_type="patient",
        target_id=patient_id,
        details={
            "probability": round(prob, 4),
            "riskLevel": risk_level,
            "encounterId": encounter_id,
            "actorRole": user["role"],
        },
    )
    return {
        "patientId": patient_id,
        "encounterId": encounter_id,
        "probability": prob,
        "riskLevel": risk_level,
    }


@router.get("/patients/{patient_id}/predictions")
def list_predictions(patient_id: int, user=Depends(get_current_user)):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT user_id FROM patients WHERE id = ?", (patient_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Patient not found")
        if user["role"] == "patient" and row[0] != user["id"]:
            raise HTTPException(status_code=403, detail="Forbidden")
        # Doctors can access all patients for demo purposes
        cur.execute(
            """SELECT id, encounter_id, probability, risk_level, model_used, created_at
               FROM predictions WHERE patient_id = ? ORDER BY created_at DESC""",
            (patient_id,),
        )
        rows = cur.fetchall()
    log_audit(
        action="prediction_view",
        actor_user_id=user["id"],
        target_type="patient",
        target_id=patient_id,
        details={"count": len(rows), "actorRole": user["role"]},
    )
    return {
        "predictions": [
            {
                "id": r[0],
                "encounterId": r[1],
                "probability": r[2],
                "riskLevel": r[3],
                "modelUsed": r[4],
                "createdAt": r[5],
            }
            for r in rows
        ]
    }
