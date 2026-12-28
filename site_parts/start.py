"""Start this site.

    python start.py [PORT]            only for you, at http://localhost:8000
    python start.py --copy            save a copy of the database now
    python start.py --back FILE       go back to a saved copy. Stop the site first

To open it for everybody, set PUBLIC_ADDRESS=https://your-address where the site is hosted. The host must add HTTPS.
The site then begins with an empty database of its own (data/live.db) and without made-up content.
"""
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DATA_FOLDER") or HERE / "data")


def read_settings():
    for file in (HERE.parent / "google.env", HERE / "site.env"):  # the owner's settings, if there are any
        for line in file.read_text().splitlines() if file.is_file() else []:
            name, equals, value = line.partition("=")
            if equals:
                os.environ.setdefault(name, value)


def public_address():
    address = os.environ.get("PUBLIC_ADDRESS", "").strip().rstrip("/")
    if address and not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?", address):
        sys.exit("PUBLIC_ADDRESS must look like https://shop.example.com")
    return address


def hold(alone):
    """A running site and --back must not use the database at the same time."""
    try:
        import fcntl
    except ImportError:  # Windows
        return None
    DATA.mkdir(parents=True, exist_ok=True)
    file = (DATA / "in_use").open("w")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB if alone else fcntl.LOCK_SH)
    except OSError:
        sys.exit("The site is running. Stop it first.")
    return file


def serve(port, practice_is_ok=False):
    import uvicorn

    import guard

    address = public_address()
    if address and guard.practice_payments(HERE / "app") and not practice_is_ok:
        sys.exit("Not opened: the payments of this site are only practice, so anybody could buy without paying. "
                 "Add a real payment company first.")  # fmt: skip
    if address and guard.payments(HERE / "app") == "razorpay" and not practice_is_ok:
        if not os.environ.get("RAZORPAY_KEY_ID", "").startswith("rzp_live_") or not os.environ.get("RAZORPAY_KEY_SECRET"):
            sys.exit("Not opened: this shop needs your Razorpay live keys, RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET.")
    if address:
        os.environ.setdefault("SAMPLE_DATA", "off")
    from app.main import create_app

    database, lock = DATA / ("live.db" if address else "site.db"), hold(alone=False)
    app = guard.Guard(create_app(str(database)), address)
    guard.keep_copies(database, DATA / "copies")
    uvicorn.run(app, host="0.0.0.0" if address else "127.0.0.1", port=port, proxy_headers=False, server_header=False,
                access_log=not address, limit_concurrency=300)  # fmt: skip
    return lock


def main():
    os.chdir(HERE)
    sys.path.insert(0, str(HERE))
    read_settings()
    database = DATA / ("live.db" if public_address() else "site.db")
    words = sys.argv[1:]
    if words == ["--copy"]:
        import guard

        if not database.is_file():
            sys.exit("There is no database yet.")
        print("Saved:", guard.save_copy(database, DATA / "copies"))
    elif len(words) == 2 and words[0] == "--back":
        import guard

        lock = hold(alone=True)
        print("Done. The database from before is in", guard.bring_back(words[1], database))
        del lock
    elif not words or len(words) == 1 and words[0].isdigit():
        serve(int(words[0]) if words else int(os.environ.get("PORT", 8000)))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
