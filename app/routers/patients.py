from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.db import get_conn, now_iso, log_audit
from app.routers.deps import get_current_user, require_roles

router = APIRouter(tags=["patients"])


class PatientCreate(BaseModel):
    userId: int | None = None
    fullName: str | None = None
    email: str | None = None
    age: int | None = None
    gender: str | None = None
    race: str | None = None
    assignedDoctorId: int | None = None


class PatientUpdate(BaseModel):
    age: int | None = None
    gender: str | None = None
    race: str | None = None


@router.get("/patients")
def list_patients(user=Depends(get_current_user)):
    with get_conn() as conn:
        cur = conn.cursor()
        if user["role"] == "admin":
            cur.execute(
                """SELECT patients.id, users.full_name, users.email, patients.age, patients.gender, patients.race
                   FROM patients JOIN users ON users.id = patients.user_id"""
            )
        elif user["role"] == "doctor":
            cur.execute(
                """SELECT patients.id, users.full_name, users.email, patients.age, patients.gender, patients.race
                   FROM doctor_patients
                   JOIN patients ON patients.id = doctor_patients.patient_id
                   JOIN users ON users.id = patients.user_id
                   WHERE doctor_patients.doctor_user_id = ?""",
                (user["id"],)
            )
            rows = cur.fetchall()
            if not rows:
                cur.execute(
                    """SELECT patients.id, users.full_name, users.email, patients.age, patients.gender, patients.race
                       FROM patients JOIN users ON users.id = patients.user_id"""
                )
                rows = cur.fetchall()
            return {
                "patients": [
                    {
                        "id": r[0],
                        "fullName": r[1],
                        "email": r[2],
                        "age": r[3],
                        "gender": r[4],
                        "race": r[5],
                    }
                    for r in rows
                ]
            }
        else:
            cur.execute(
                """SELECT patients.id, users.full_name, users.email, patients.age, patients.gender, patients.race
                   FROM patients JOIN users ON users.id = patients.user_id
                   WHERE patients.user_id = ?""",
                (user["id"],)
            )
        rows = cur.fetchall()
    return {
        "patients": [
            {
                "id": r[0],
                "fullName": r[1],
                "email": r[2],
                "age": r[3],
                "gender": r[4],
                "race": r[5],
            }
            for r in rows
        ]
    }


@router.get("/patients/{patient_id}")
def get_patient(patient_id: int, user=Depends(get_current_user)):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT patients.id, users.full_name, users.email, patients.age, patients.gender, patients.race, patients.user_id
               FROM patients JOIN users ON users.id = patients.user_id
               WHERE patients.id = ?""",
            (patient_id,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Patient not found")
        if user["role"] == "patient" and row[6] != user["id"]:
            raise HTTPException(status_code=403, detail="Forbidden")
        if user["role"] == "doctor":
            cur.execute(
                "SELECT 1 FROM doctor_patients WHERE doctor_user_id = ? AND patient_id = ?",
                (user["id"], patient_id),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=403, detail="Forbidden")
    log_audit(
        action="patient_record_view",
        actor_user_id=user["id"],
        target_type="patient",
        target_id=patient_id,
        details={"actorRole": user["role"]},
    )
    return {
        "id": row[0],
        "fullName": row[1],
        "email": row[2],
        "age": row[3],
        "gender": row[4],
        "race": row[5],
    }


@router.patch("/patients/{patient_id}")
def update_patient(patient_id: int, payload: PatientUpdate, user=Depends(get_current_user)):
    fields: list[str] = []
    values: list[object] = []

    if payload.age is not None:
        if payload.age < 0 or payload.age > 120:
            raise HTTPException(status_code=400, detail="Age must be between 0 and 120")
        fields.append("age = ?")
        values.append(payload.age)
    if payload.gender is not None:
        gender = payload.gender.strip()
        if not gender:
            raise HTTPException(status_code=400, detail="Gender cannot be empty")
        fields.append("gender = ?")
        values.append(gender)
    if payload.race is not None:
        race = payload.race.strip()
        if not race:
            raise HTTPException(status_code=400, detail="Race cannot be empty")
        fields.append("race = ?")
        values.append(race)

    if not fields:
        raise HTTPException(status_code=400, detail="No fields provided")

    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT patients.id, patients.user_id
               FROM patients
               WHERE patients.id = ?""",
            (patient_id,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Patient not found")

        patient_user_id = row[1]
        if user["role"] == "patient" and patient_user_id != user["id"]:
            raise HTTPException(status_code=403, detail="Forbidden")
        if user["role"] not in {"admin", "doctor", "patient"}:
            raise HTTPException(status_code=403, detail="Forbidden")

        values.append(patient_id)
        cur.execute(f"UPDATE patients SET {', '.join(fields)} WHERE id = ?", values)
        conn.commit()

        cur.execute(
            """SELECT patients.id, users.full_name, users.email, patients.age, patients.gender, patients.race
               FROM patients JOIN users ON users.id = patients.user_id
               WHERE patients.id = ?""",
            (patient_id,),
        )
        updated = cur.fetchone()

    log_audit(
        action="patient_record_update",
        actor_user_id=user["id"],
        target_type="patient",
        target_id=patient_id,
        details={
            "age": payload.age,
            "gender": payload.gender,
            "race": payload.race,
        },
    )
    return {
        "id": updated[0],
        "fullName": updated[1],
        "email": updated[2],
        "age": updated[3],
        "gender": updated[4],
        "race": updated[5],
    }


@router.post("/patients")
def create_patient(payload: PatientCreate, user=Depends(get_current_user)):
    require_roles(user, {"admin", "doctor"})
    with get_conn() as conn:
        cur = conn.cursor()
        user_id = payload.userId
        if user_id is None:
            raise HTTPException(status_code=400, detail="userId required")
        cur.execute(
            "INSERT INTO patients (user_id, age, gender, race, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, payload.age, payload.gender, payload.race, now_iso()),
        )
        patient_id = cur.lastrowid
        if payload.assignedDoctorId:
            cur.execute(
                "INSERT OR IGNORE INTO doctor_patients (doctor_user_id, patient_id) VALUES (?, ?)",
                (payload.assignedDoctorId, patient_id),
            )
        conn.commit()
    log_audit(
        action="patient_record_create",
        actor_user_id=user["id"],
        target_type="patient",
        target_id=patient_id,
        details={"userId": payload.userId, "assignedDoctorId": payload.assignedDoctorId},
    )
    return {"message": "Patient created", "patientId": patient_id}
