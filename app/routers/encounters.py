from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.db import get_conn, now_iso
from app.routers.deps import get_current_user, require_roles, doctor_has_assignments

router = APIRouter(tags=["encounters"])


class EncounterCreate(BaseModel):
    patientId: int
    timeInHospital: int | None = None
    numProcedures: int | None = None
    numMedications: int | None = None
    emergencyVisits: int | None = None
    inpatientVisits: int | None = None
    outpatientVisits: int | None = None


def _ensure_access(user, patient_id: int):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT user_id FROM patients WHERE id = ?", (patient_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Patient not found")
        if user["role"] == "patient" and row[0] != user["id"]:
            raise HTTPException(status_code=403, detail="Forbidden")
        # Doctors can access all patients for demo purposes


@router.post("/encounters")
def create_encounter(payload: EncounterCreate, user=Depends(get_current_user)):
    require_roles(user, {"admin", "doctor"})
    _ensure_access(user, payload.patientId)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO encounters
               (patient_id, time_in_hospital, num_procedures, num_medications,
                emergency_visits, inpatient_visits, outpatient_visits, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                payload.patientId,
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
        conn.commit()
    return {"message": "Encounter created", "encounterId": encounter_id}


@router.get("/patients/{patient_id}/encounters")
def list_encounters(patient_id: int, user=Depends(get_current_user)):
    _ensure_access(user, patient_id)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT id, time_in_hospital, num_procedures, num_medications, emergency_visits,
                      inpatient_visits, outpatient_visits, created_at
               FROM encounters WHERE patient_id = ? ORDER BY created_at DESC""",
            (patient_id,),
        )
        rows = cur.fetchall()
    return {
        "encounters": [
            {
                "id": r[0],
                "timeInHospital": r[1],
                "numProcedures": r[2],
                "numMedications": r[3],
                "emergencyVisits": r[4],
                "inpatientVisits": r[5],
                "outpatientVisits": r[6],
                "createdAt": r[7],
            }
            for r in rows
        ]
    }
