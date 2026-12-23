"""Gives an account a staff role. Only the person who runs the server can do this:

    python -m app.staff DATABASE EMAIL ROLE
"""
import sqlite3
import sys

ROLES = ("customer", "restaurant", "courier")


def set_role(db_path, email: str, role: str) -> None:
    if role not in ROLES:
        raise ValueError(f"The role must be one of: {', '.join(ROLES)}")
    con = sqlite3.connect(str(db_path))
    try:
        changed = con.execute(
            "UPDATE users SET role = ? WHERE email = ?", (role, email.lower())
        ).rowcount
        con.commit()
    finally:
        con.close()
    if changed == 0:
        raise ValueError(f"There is no account for {email}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    set_role(*sys.argv[1:])
