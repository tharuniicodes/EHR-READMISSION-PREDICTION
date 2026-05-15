from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.db import get_conn, now_iso
from app.routers.deps import get_current_user, require_roles

router = APIRouter(tags=["actions"])


class AppointmentRequest(BaseModel):
    patientId: int
    scheduledAt: str
    reason: str | None = None


class NotificationRequest(BaseModel):
    patientId: int
    channel: str = "in_app"
    message: str


@router.post("/appointments")
def create_appointment(payload: AppointmentRequest, user=Depends(get_current_user)):
    require_roles(user, {"doctor", "admin"})
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO appointments (patient_id, scheduled_at, reason, created_at) VALUES (?, ?, ?, ?)",
            (payload.patientId, payload.scheduledAt, payload.reason, now_iso()),
        )
        conn.commit()
    return {"message": "Appointment scheduled"}


@router.post("/notifications")
def create_notification(payload: NotificationRequest, user=Depends(get_current_user)):
    require_roles(user, {"doctor", "admin"})
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO notifications (patient_id, channel, message, created_at) VALUES (?, ?, ?, ?)",
            (payload.patientId, payload.channel, payload.message, now_iso()),
        )
        conn.commit()
    return {"message": "Notification queued"}


@router.get("/patients/{patient_id}/report")
def patient_report(patient_id: int, user=Depends(get_current_user)):
    require_roles(user, {"doctor", "admin", "patient"})
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT patients.id, users.full_name, users.email, patients.age, patients.gender, patients.race
               FROM patients JOIN users ON users.id = patients.user_id
               WHERE patients.id = ?""",
            (patient_id,),
        )
        patient = cur.fetchone()
        if not patient:
            raise HTTPException(status_code=404, detail="Patient not found")
        cur.execute(
            "SELECT prediction_risk, created_at FROM patient_history WHERE patient_id = ? ORDER BY created_at DESC LIMIT 5",
            (patient_id,),
        )
        history = cur.fetchall()
    return {
        "patient": {
            "id": patient[0],
            "name": patient[1],
            "email": patient[2],
            "age": patient[3],
            "gender": patient[4],
            "race": patient[5],
        },
        "recentHistory": [
            {"risk": h[0], "createdAt": h[1]} for h in history
        ],
    }
