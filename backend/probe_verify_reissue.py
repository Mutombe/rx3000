"""Prove the handover file matches the live record. Prints no secret.

Reads the issued password out of the file, checks it against the hash stored
in production, and prints only whether it matched. A handover note nobody
verified is a support call tomorrow morning.
"""
import io, os, sys
def _t():
    for line in io.open(".env", encoding="utf-8", newline="").read().splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")
os.environ["DATABASE_URL"] = _t()
from sqlalchemy import text
from app.database import SessionLocal
from app import auth

who = sys.argv[1] if len(sys.argv) > 1 else "fmatsitsiro"
path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    f"new-login-{who}.txt")

fields, secret = [], ""
for line in io.open(path, encoding="utf-8", newline="").read().splitlines():
    if line.startswith("password:"):
        secret = line.split(":", 1)[1].strip()
        fields.append("password: " + "*" * len(secret) + f"  ({len(secret)} chars)")
    elif line.strip():
        fields.append(line)
print(f"=== {path} ===")
for f in fields:
    print("  " + f)

with SessionLocal() as db:
    for r in db.execute(text(
        "select u.id, u.username, u.full_name, u.role, u.active,"
        " u.pin_hash is not null has_pin, u.password_hash, b.name branch"
        " from users u left join branches b on b.id=u.branch_id"
        " where u.username = :w"), {"w": who}):
        print("\n=== live record ===")
        print(f"  #{r.id} {r.username} / {r.full_name}")
        print(f"  role {r.role} / branch {r.branch} / active={r.active}")
        print(f"  till PIN set: {r.has_pin}")
        ok = auth.verify_password(secret, r.password_hash)
        print(f"\n  the password in the file signs her in: {ok}")
        if not ok:
            sys.exit("MISMATCH - the file and the record disagree")
