"""Create an officer or admin account from the command line (citizens register themselves on the website).

    python -m backend.app.create_user --role officer --name "A. Patil" --email a.patil@gmail.com \
        --password "Strong@123" --department "Water Supply Department" --ward Ward-1
"""
import argparse
from sqlalchemy import select
from .auth import hash_password
from .database import SessionLocal
from .models import Department, User
from .seed import seed


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=["officer", "admin"], required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--department", help="exact department name (officers only)")
    ap.add_argument("--ward")
    ap.add_argument("--phone")
    a = ap.parse_args()
    seed()                                              # makes sure the tables and departments exist
    with SessionLocal() as db:
        dept = None
        if a.role == "officer":
            dept = db.scalar(select(Department).where(Department.name == a.department))
            if not dept:
                names = ", ".join(d.name for d in db.scalars(select(Department)))
                raise SystemExit(f"Unknown department. Use one of: {names}")
        if db.scalar(select(User).where(User.email == a.email.strip().lower())):
            raise SystemExit("That email already exists")
        db.add(User(name=a.name, email=a.email.strip().lower(), password_hash=hash_password(a.password), role=a.role,
                    department_id=dept.id if dept else None, ward=a.ward, phone=a.phone))
        db.commit()
    print(f"Created {a.role} {a.email}")


if __name__ == "__main__":
    main()
