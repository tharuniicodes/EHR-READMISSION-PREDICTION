from fastapi import APIRouter, Depends, HTTPException, Query
from app.db import get_conn
from app.routers.deps import get_current_user, require_roles, doctor_has_assignments

router = APIRouter(tags=["alerts"])


def _authorize_patient(user, patient_id: int):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT user_id FROM patients WHERE id = ?", (patient_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Patient not found")
        if user["role"] == "patient" and row[0] != user["id"]:
            raise HTTPException(status_code=403, detail="Forbidden")
        # Doctors can access all patients for demo purposes


@router.get("/alerts")
def all_alerts(
    severity: str | None = Query(None),
    unread: bool | None = Query(None),
    user=Depends(get_current_user)
):
    require_roles(user, {"admin", "doctor"})
    with get_conn() as conn:
        cur = conn.cursor()
        query = "SELECT id, patient_id, type, message, severity, is_read, created_at FROM alerts"
        clauses = []
        params: list = []
        if severity:
            clauses.append("severity = ?")
            params.append(severity)
        if unread is True:
            clauses.append("is_read = 0")
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY created_at DESC"
        cur.execute(query, params)
        rows = cur.fetchall()
    return {
        "alerts": [
            {
                "id": r[0],
                "patientId": r[1],
                "type": r[2],
                "message": r[3],
                "severity": r[4],
                "isRead": bool(r[5]),
                "createdAt": r[6],
            }
            for r in rows
        ]
    }


@router.get("/patients/{patient_id}/alerts")
def patient_alerts(patient_id: int, user=Depends(get_current_user)):
    _authorize_patient(user, patient_id)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, patient_id, type, message, severity, is_read, created_at FROM alerts WHERE patient_id = ? ORDER BY created_at DESC",
            (patient_id,),
        )
        rows = cur.fetchall()
    return {
        "alerts": [
            {
                "id": r[0],
                "patientId": r[1],
                "type": r[2],
                "message": r[3],
                "severity": r[4],
                "isRead": bool(r[5]),
                "createdAt": r[6],
            }
            for r in rows
        ]
    }


@router.patch("/alerts/{alert_id}/read")
def mark_read(alert_id: int, user=Depends(get_current_user)):
    require_roles(user, {"admin", "doctor"})
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("UPDATE alerts SET is_read = 1 WHERE id = ?", (alert_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Alert not found")
        conn.commit()
    return {"message": "Alert marked as read"}
