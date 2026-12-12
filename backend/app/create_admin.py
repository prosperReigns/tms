"""Create the first UrbanFlow administrator from environment variables.

Run once after migrations:
  BOOTSTRAP_ADMIN_EMAIL=admin@example.com BOOTSTRAP_ADMIN_NAME="UrbanFlow Admin" \
  BOOTSTRAP_ADMIN_PASSWORD='use-a-long-unique-password' python -m app.create_admin
"""
import os
from sqlalchemy import func, select

from app.main import SessionLocal, User, UserRole, password_hash


def main():
    email = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    name = os.environ.get("BOOTSTRAP_ADMIN_NAME", "UrbanFlow Administrator").strip()
    password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if not email or not password:
        raise SystemExit("Set BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD.")
    if len(password) < 12:
        raise SystemExit("Administrator password must be at least 12 characters.")
    with SessionLocal() as db:
        existing = db.scalar(select(User).where(func.lower(User.email) == email))
        if existing:
            raise SystemExit("A user with that email already exists; no changes made.")
        user = User(email=email, full_name=name, password_hash=password_hash.hash(password), role=UserRole.admin.value)
        db.add(user)
        db.commit()
        print(f"Administrator account created: {email}")


if __name__ == "__main__":
    main()
