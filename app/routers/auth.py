from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from app.db import get_conn, now_iso, log_audit
from app.security import hash_password, verify_password, create_access_token

router = APIRouter(prefix="/auth", tags=["auth"])


class SignupRequest(BaseModel):
    fullName: str
    email: str
    password: str
    role: str | None = None
    age: int | None = None
    gender: str | None = None
    race: str | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


@router.post("/signup")
def signup(payload: SignupRequest, request: Request):
    role = "patient"
    is_approved = 0
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM users WHERE email = ?", (payload.email.lower(),))
        if cur.fetchone():
            raise HTTPException(status_code=400, detail="Email already exists")
        if payload.role == "admin":
            cur.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'")
            admin_count = cur.fetchone()[0]
            if admin_count == 0:
                role = "admin"
                is_approved = 1
        elif payload.role in {"doctor", "patient"}:
            role = payload.role
        base_username = payload.email.split("@")[0]
        username = base_username
        i = 1
        cur.execute("SELECT 1 FROM users WHERE username = ?", (username,))
        while cur.fetchone():
            username = f"{base_username}{i}"
            i += 1
            cur.execute("SELECT 1 FROM users WHERE username = ?", (username,))
        cur.execute(
            """INSERT INTO users
               (full_name, email, password_hash, role, created_at, username, is_active, is_approved)
               VALUES (?, ?, ?, ?, ?, ?, 1, ?)""",
            (
                payload.fullName,
                payload.email.lower(),
                hash_password(payload.password),
                role,
                now_iso(),
                username,
                is_approved,
            ),
        )
        user_id = cur.lastrowid
        if role == "patient":
            cur.execute(
                "INSERT INTO patients (user_id, age, gender, race, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, payload.age, payload.gender, payload.race, now_iso()),
            )
        conn.commit()

    log_audit(
        action="signup",
        actor_user_id=user_id,
        target_type="user",
        target_id=user_id,
        details={"role": role, "approved": bool(is_approved)},
        ip_address=request.client.host if request.client else None,
        status="success",
    )

    if is_approved != 1:
        return {
            "token": None,
            "role": role,
            "userId": user_id,
            "approved": False,
            "message": "Signup complete. Awaiting admin approval.",
        }

    token = create_access_token({"sub": user_id, "role": role})
    return {"token": token, "role": role, "userId": user_id, "approved": True}


@router.post("/login")
def login(payload: LoginRequest, request: Request):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT id, password_hash, role, full_name, is_active, is_approved
               FROM users WHERE email = ?""",
            (payload.email.lower(),),
        )
        row = cur.fetchone()
        if not row or not verify_password(payload.password, row[1]):
            log_audit(
                action="login",
                actor_user_id=row[0] if row else None,
                target_type="auth",
                details={"email": payload.email.lower()},
                ip_address=request.client.host if request.client else None,
                status="failed",
            )
            raise HTTPException(status_code=401, detail="Invalid email or password")
        user_id = row[0]
        role = row[2]
        if int(row[4] or 0) != 1:
            log_audit(
                action="login",
                actor_user_id=user_id,
                target_type="auth",
                target_id=user_id,
                details={"reason": "deactivated"},
                ip_address=request.client.host if request.client else None,
                status="denied",
            )
            raise HTTPException(status_code=403, detail="Account is deactivated")
        if int(row[5] or 0) != 1:
            log_audit(
                action="login",
                actor_user_id=user_id,
                target_type="auth",
                target_id=user_id,
                details={"reason": "pending_approval"},
                ip_address=request.client.host if request.client else None,
                status="denied",
            )
            raise HTTPException(status_code=403, detail="Account pending admin approval")
        cur.execute("UPDATE users SET last_login = ? WHERE id = ?", (now_iso(), user_id))
        conn.commit()

    token = create_access_token({"sub": user_id, "role": role})
    log_audit(
        action="login",
        actor_user_id=user_id,
        target_type="auth",
        target_id=user_id,
        details={"role": role},
        ip_address=request.client.host if request.client else None,
        status="success",
    )
    return {"token": token, "role": role, "userId": user_id, "fullName": row[3]}
