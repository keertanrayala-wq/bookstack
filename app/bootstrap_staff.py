"""Create or promote a staff account for initial deployment."""
import os
from sqlalchemy import select
from .main import SessionLocal, User, hash_password

email = os.environ.get("STAFF_EMAIL")
password = os.environ.get("STAFF_PASSWORD")
name = os.environ.get("STAFF_NAME", "Library Staff")
if not email or not password or len(password) < 8:
    raise SystemExit("Set STAFF_EMAIL and STAFF_PASSWORD (at least 8 characters).")
with SessionLocal() as db:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user:
        user.role = "staff"
        user.password_hash = hash_password(password)
        user.active = True
    else:
        db.add(User(email=email.strip().lower(), name=name, password_hash=hash_password(password), role="staff"))
    db.commit()
print(f"Staff account ready: {email}")
