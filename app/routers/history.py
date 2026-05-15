from fastapi import APIRouter, Depends, HTTPException
from app.db import get_conn, log_audit
from app.routers.deps import get_current_user, doctor_has_assignments

router = APIRouter(tags=["history"])


def _authorize(user, patient_id: int):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT user_id FROM patients WHERE id = ?", (patient_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Patient not found")
        if user["role"] == "patient" and row[0] != user["id"]:
            raise HTTPException(status_code=403, detail="Forbidden")
        # Doctors can access all patients for demo purposes


@router.get("/patients/{patient_id}/history")
def patient_history(patient_id: int, user=Depends(get_current_user)):
    _authorize(user, patient_id)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT id, admission_date, discharge_date, diagnosis, prediction_risk, created_at
               FROM patient_history WHERE patient_id = ? ORDER BY created_at DESC""",
            (patient_id,),
        )
        rows = cur.fetchall()
    log_audit(
        action="patient_history_view",
        actor_user_id=user["id"],
        target_type="patient",
        target_id=patient_id,
        details={"count": len(rows), "actorRole": user["role"]},
    )
    return {
        "history": [
            {
                "id": r[0],
                "admissionDate": r[1],
                "dischargeDate": r[2],
                "diagnosis": r[3],
                "predictionRisk": r[4],
                "createdAt": r[5],
            }
            for r in rows
        ]
    }


@router.get("/patients/{patient_id}/risk-summary")
def risk_summary(patient_id: int, user=Depends(get_current_user)):
    _authorize(user, patient_id)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT prediction_risk, created_at FROM patient_history
               WHERE patient_id = ? ORDER BY created_at DESC""",
            (patient_id,),
        )
        rows = cur.fetchall()
    log_audit(
        action="patient_risk_summary_view",
        actor_user_id=user["id"],
        target_type="patient",
        target_id=patient_id,
        details={"count": len(rows), "actorRole": user["role"]},
    )
    if not rows:
        return {"latestRisk": None, "averageRisk": None, "highestRisk": None}
    risks = [r[0] for r in rows]
    return {
        "latestRisk": risks[0],
        "averageRisk": sum(risks) / len(risks),
        "highestRisk": max(risks),
    }


@router.get("/patients/{patient_id}/risk-timeline")
def risk_timeline(patient_id: int, user=Depends(get_current_user)):
    _authorize(user, patient_id)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT created_at, prediction_risk FROM patient_history
               WHERE patient_id = ? ORDER BY created_at ASC""",
            (patient_id,),
        )
        rows = cur.fetchall()
    log_audit(
        action="patient_risk_timeline_view",
        actor_user_id=user["id"],
        target_type="patient",
        target_id=patient_id,
        details={"count": len(rows), "actorRole": user["role"]},
    )
    return [
        {"date": r[0][:10] if r[0] else None, "risk": r[1]}
        for r in rows
    ]
