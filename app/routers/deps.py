from fastapi import Header, HTTPException, Query
from app.db import get_conn
from app.security import decode_token


def get_current_user(
    authorization: str | None = Header(None),
    x_auth_token: str | None = Header(None),
    token: str | None = Query(None),
):
    if not authorization and x_auth_token:
        authorization = f"Bearer {x_auth_token}"
    if not authorization and token:
        authorization = f"Bearer {token}"
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized")
    token = authorization.split(" ", 1)[1]
    try:
        payload = decode_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid token")
    try:
        user_id = int(user_id)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid token")
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, full_name, email, role, created_at, is_active, is_approved FROM users WHERE id = ?",
            (user_id,),
        )
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="User not found")
    if int(row[5] or 0) != 1:
        raise HTTPException(status_code=403, detail="Account deactivated")
    if int(row[6] or 0) != 1:
        raise HTTPException(status_code=403, detail="Account pending approval")
    return {
        "id": row[0],
        "fullName": row[1],
        "email": row[2],
        "role": row[3],
        "createdAt": row[4],
        "isActive": bool(row[5]),
        "isApproved": bool(row[6]),
    }


def require_roles(user, allowed: set[str]):
    if user["role"] not in allowed:
        raise HTTPException(status_code=403, detail="Forbidden")


def doctor_has_assignments(doctor_user_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT 1 FROM doctor_patients WHERE doctor_user_id = ? LIMIT 1",
            (doctor_user_id,),
        )
        return cur.fetchone() is not None
