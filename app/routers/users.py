from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from app.db import get_conn, now_iso, log_audit
from app.security import hash_password
from app.routers.deps import get_current_user, require_roles

router = APIRouter(tags=["users"])


class UserCreate(BaseModel):
    fullName: str
    email: str
    password: str
    role: str
    age: int | None = None
    gender: str | None = None
    race: str | None = None
    assignedDoctorId: int | None = None
    isActive: bool | None = True
    isApproved: bool | None = True


class UserUpdate(BaseModel):
    fullName: str | None = None
    email: str | None = None
    role: str | None = None
    age: int | None = None
    gender: str | None = None
    race: str | None = None
    assignedDoctorId: int | None = None


class ResetPassword(BaseModel):
    password: str


class UserStatusUpdate(BaseModel):
    isActive: bool | None = None
    isApproved: bool | None = None
    role: str | None = None


@router.get("/users")
def list_users(q: str | None = Query(None), user=Depends(get_current_user)):
    require_roles(user, {"admin"})
    with get_conn() as conn:
        cur = conn.cursor()
        if q:
            cur.execute(
                """SELECT id, full_name, email, role, created_at, last_login, is_active, is_approved
                   FROM users
                   WHERE full_name LIKE ? OR email LIKE ?
                   ORDER BY created_at DESC""",
                (f"%{q}%", f"%{q}%"),
            )
        else:
            cur.execute(
                """SELECT id, full_name, email, role, created_at, last_login, is_active, is_approved
                   FROM users ORDER BY created_at DESC"""
            )
        rows = cur.fetchall()
    return {
        "users": [
            {
                "id": r[0],
                "fullName": r[1],
                "email": r[2],
                "role": r[3],
                "createdAt": r[4],
                "lastLogin": r[5],
                "isActive": bool(r[6]) if r[6] is not None else True,
                "isApproved": bool(r[7]) if r[7] is not None else True,
            }
            for r in rows
        ]
    }


@router.post("/users")
def create_user(payload: UserCreate, user=Depends(get_current_user)):
    require_roles(user, {"admin"})
    if payload.role not in {"admin", "doctor", "patient"}:
        raise HTTPException(status_code=400, detail="Invalid role")
    is_active = 1 if payload.isActive is not False else 0
    is_approved = 1 if payload.isApproved is not False else 0
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM users WHERE email = ?", (payload.email.lower(),))
        if cur.fetchone():
            raise HTTPException(status_code=400, detail="Email already exists")
        base_username = payload.email.split("@")[0]
        username = base_username
        suffix = 1
        cur.execute("SELECT 1 FROM users WHERE username = ?", (username,))
        while cur.fetchone():
            username = f"{base_username}{suffix}"
            suffix += 1
            cur.execute("SELECT 1 FROM users WHERE username = ?", (username,))
        cur.execute(
            """INSERT INTO users
               (full_name, email, password_hash, role, created_at, username, is_active, is_approved)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                payload.fullName,
                payload.email.lower(),
                hash_password(payload.password),
                payload.role,
                now_iso(),
                username,
                is_active,
                is_approved,
            ),
        )
        user_id = cur.lastrowid
        if payload.role == "patient":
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
        action="admin_user_create",
        actor_user_id=user["id"],
        target_type="user",
        target_id=user_id,
        details={"role": payload.role, "isActive": bool(is_active), "isApproved": bool(is_approved)},
    )
    return {"message": "User created", "userId": user_id}

@router.get("/users/{user_id}")
def get_user(user_id: int, user=Depends(get_current_user)):
    require_roles(user, {"admin"})
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT id, full_name, email, role, created_at, last_login, is_active, is_approved
               FROM users WHERE id = ?""",
            (user_id,),
        )
        u = cur.fetchone()
        if not u:
            raise HTTPException(status_code=404, detail="User not found")
        cur.execute("SELECT id, age, gender, race FROM patients WHERE user_id = ?", (user_id,))
        p = cur.fetchone()
    details = {
        "age": p[1] if p else None,
        "gender": p[2] if p else None,
        "race": p[3] if p else None,
    }
    return {
        "user": {
            "id": u[0],
            "fullName": u[1],
            "email": u[2],
            "role": u[3],
            "createdAt": u[4],
            "lastLogin": u[5],
            "isActive": bool(u[6]) if u[6] is not None else True,
            "isApproved": bool(u[7]) if u[7] is not None else True,
        },
        "details": details,
    }

@router.put("/users/{user_id}")
def update_user(user_id: int, payload: UserUpdate, user=Depends(get_current_user)):
    require_roles(user, {"admin"})
    if payload.role is not None and payload.role not in {"admin", "doctor", "patient"}:
        raise HTTPException(status_code=400, detail="Invalid role")
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, role FROM users WHERE id = ?", (user_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        cur.execute(
            "UPDATE users SET full_name = COALESCE(?, full_name), email = COALESCE(?, email), role = COALESCE(?, role) WHERE id = ?",
            (payload.fullName, payload.email.lower() if payload.email else None, payload.role, user_id),
        )
        if row[1] == "patient" or payload.role == "patient":
            cur.execute("SELECT id FROM patients WHERE user_id = ?", (user_id,))
            patient_row = cur.fetchone()
            if not patient_row:
                cur.execute(
                    "INSERT INTO patients (user_id, age, gender, race, created_at) VALUES (?, ?, ?, ?, ?)",
                    (user_id, payload.age, payload.gender, payload.race, now_iso()),
                )
                patient_id = cur.lastrowid
            else:
                patient_id = patient_row[0]
                cur.execute(
                    "UPDATE patients SET age = COALESCE(?, age), gender = COALESCE(?, gender), race = COALESCE(?, race) WHERE id = ?",
                    (payload.age, payload.gender, payload.race, patient_id),
                )
            if payload.assignedDoctorId:
                cur.execute(
                    "INSERT OR IGNORE INTO doctor_patients (doctor_user_id, patient_id) VALUES (?, ?)",
                    (payload.assignedDoctorId, patient_id),
                )
        conn.commit()
    log_audit(
        action="admin_user_update",
        actor_user_id=user["id"],
        target_type="user",
        target_id=user_id,
        details={
            "role": payload.role,
            "age": payload.age,
            "gender": payload.gender,
            "race": payload.race,
            "assignedDoctorId": payload.assignedDoctorId,
        },
    )
    return {"message": "User updated"}


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, payload: ResetPassword, user=Depends(get_current_user)):
    require_roles(user, {"admin"})
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(payload.password), user_id))
        conn.commit()
    log_audit(
        action="admin_password_reset",
        actor_user_id=user["id"],
        target_type="user",
        target_id=user_id,
    )
    return {"message": "Password reset"}


@router.patch("/users/{user_id}/status")
def update_user_status(user_id: int, payload: UserStatusUpdate, user=Depends(get_current_user)):
    require_roles(user, {"admin"})
    fields: list[str] = []
    values: list[object] = []
    if payload.role is not None:
        if payload.role not in {"admin", "doctor", "patient"}:
            raise HTTPException(status_code=400, detail="Invalid role")
        fields.append("role = ?")
        values.append(payload.role)
    if payload.isActive is not None:
        fields.append("is_active = ?")
        values.append(1 if payload.isActive else 0)
    if payload.isApproved is not None:
        fields.append("is_approved = ?")
        values.append(1 if payload.isApproved else 0)
    if not fields:
        raise HTTPException(status_code=400, detail="No status fields provided")

    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM users WHERE id = ?", (user_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="User not found")
        values.append(user_id)
        cur.execute(f"UPDATE users SET {', '.join(fields)} WHERE id = ?", values)
        conn.commit()
        cur.execute(
            """SELECT id, full_name, email, role, created_at, last_login, is_active, is_approved
               FROM users WHERE id = ?""",
            (user_id,),
        )
        row = cur.fetchone()

    log_audit(
        action="admin_user_status_update",
        actor_user_id=user["id"],
        target_type="user",
        target_id=user_id,
        details={
            "role": payload.role,
            "isActive": payload.isActive,
            "isApproved": payload.isApproved,
        },
    )
    return {
        "user": {
            "id": row[0],
            "fullName": row[1],
            "email": row[2],
            "role": row[3],
            "createdAt": row[4],
            "lastLogin": row[5],
            "isActive": bool(row[6]) if row[6] is not None else True,
            "isApproved": bool(row[7]) if row[7] is not None else True,
        }
    }


@router.delete("/users/{user_id}")
def delete_user(user_id: int, user=Depends(get_current_user)):
    require_roles(user, {"admin"})
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM doctor_patients WHERE doctor_user_id = ?", (user_id,))
        cur.execute("DELETE FROM doctor_patients WHERE patient_id IN (SELECT id FROM patients WHERE user_id = ?)", (user_id,))
        cur.execute("DELETE FROM predictions WHERE patient_id IN (SELECT id FROM patients WHERE user_id = ?)", (user_id,))
        cur.execute("DELETE FROM encounters WHERE patient_id IN (SELECT id FROM patients WHERE user_id = ?)", (user_id,))
        cur.execute("DELETE FROM patients WHERE user_id = ?", (user_id,))
        cur.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
    log_audit(
        action="admin_user_delete",
        actor_user_id=user["id"],
        target_type="user",
        target_id=user_id,
    )
    return {"message": "User deleted"}
