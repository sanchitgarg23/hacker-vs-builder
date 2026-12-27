import os

DATABASE_URL = os.environ["DATABASE_URL"]
TOKEN_SECRET = os.environ["TOKEN_SECRET"]
STAFF_EMAIL = os.getenv("STAFF_EMAIL", "")
