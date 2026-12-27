import sqlite3

TABLES = """
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, salt BLOB NOT NULL, hash BLOB NOT NULL,
    wallet_cents INTEGER NOT NULL DEFAULT 0, voucher_cents INTEGER NOT NULL DEFAULT 500);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS payouts(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, amount_cents INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tools(
    id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL, title TEXT NOT NULL, day_cents INTEGER NOT NULL, deposit_cents INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS helpers(owner_id INTEGER NOT NULL, user_id INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(owner_id, user_id));
CREATE TABLE IF NOT EXISTS bookings(
    id INTEGER PRIMARY KEY, tool_id INTEGER NOT NULL, renter_id INTEGER NOT NULL, first_day TEXT NOT NULL, last_day TEXT NOT NULL,
    title TEXT NOT NULL, rent_cents INTEGER NOT NULL, voucher_cents INTEGER NOT NULL, deposit_cents INTEGER NOT NULL,
    damage_cents INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'requested');
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, booking_id INTEGER NOT NULL, sender_id INTEGER NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reviews(booking_id INTEGER PRIMARY KEY, tool_id INTEGER NOT NULL, stars INTEGER NOT NULL, text TEXT NOT NULL);
"""


class Database:
    def __init__(self, path):
        self.path = path
        con = self.connect()
        con.executescript(TABLES)
        con.close()

    def connect(self):
        con = sqlite3.connect(self.path, check_same_thread=False, timeout=15, isolation_level=None)
        con.row_factory = sqlite3.Row
        return con

    def plain(self):
        con = self.connect()
        try:
            yield con
        finally:
            con.close()

    def transaction(self):
        con = self.connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.execute("COMMIT")
        finally:
            con.close()
