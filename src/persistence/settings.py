import sqlite3
from pathlib import Path

DATA_DIR = Path("data")
DB_PATH = DATA_DIR / "settings.db"


class SettingsRepository:
    def __init__(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(DB_PATH)
        self._init()

    def _init(self):
        cur = self.conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS disks (
            chat_id INTEGER,
            alias TEXT,
            token TEXT,
            is_default INTEGER,
            PRIMARY KEY (chat_id, alias)
        )
        """)
        self.conn.commit()

    def add_disk(self, chat_id: int, alias: str, token: str):
        cur = self.conn.cursor()
        cur.execute(
            "INSERT OR REPLACE INTO disks(chat_id, alias, token, is_default) "
            "VALUES (?, ?, ?, COALESCE((SELECT is_default FROM disks WHERE chat_id=? AND alias=?), 0))",
            (chat_id, alias, token, chat_id, alias)
        )
        self.conn.commit()

    def set_default(self, chat_id: int, alias: str):
        cur = self.conn.cursor()
        cur.execute("UPDATE disks SET is_default=0 WHERE chat_id=?", (chat_id,))
        cur.execute("UPDATE disks SET is_default=1 WHERE chat_id=? AND alias=?", (chat_id, alias))
        self.conn.commit()

    def get_disk(self, chat_id: int, alias: str | None):
        cur = self.conn.cursor()
        if alias:
            cur.execute("SELECT token FROM disks WHERE chat_id=? AND alias=?", (chat_id, alias))
        else:
            cur.execute("SELECT token FROM disks WHERE chat_id=? AND is_default=1", (chat_id,))
        row = cur.fetchone()
        return row[0] if row else None

    def list_disks(self, chat_id: int):
        cur = self.conn.cursor()
        cur.execute("SELECT alias, is_default FROM disks WHERE chat_id=? ORDER BY alias", (chat_id,))
        return cur.fetchall()
