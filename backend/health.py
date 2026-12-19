"""Readiness checks for the services required by the two search pages."""

from contextlib import closing
import os

from mysql.connector import Error

from backend.positions import SNAPSHOT
from database.mysql_positions import connect
from retrieval.search import INDEX


def readiness():
    history = False
    if os.getenv("GROUP8_SOURCE") == "snapshot":
        positions = SNAPSHOT.is_file()
    else:
        try:
            with closing(connect()) as db, closing(db.cursor()) as cursor:
                cursor.execute("SELECT 1 FROM 职位 LIMIT 1")
                positions = cursor.fetchone() is not None
                cursor.execute("SHOW TABLES")
                history = {"登录账号","登录会话","ai会话","ai问答","ai职位引用","ai政策引用"}.issubset(r[0].casefold() for r in cursor.fetchall())
        except (Error, ValueError):
            positions = False
    from backend.chat import KEY_FILE
    configured = bool(os.getenv("DEEPSEEK_API_KEY", "").strip())
    if not configured:
        try:
            configured = bool(KEY_FILE.read_text(encoding="utf8").strip())
        except (OSError, UnicodeError):
            pass
    return {"positions": positions, "documents": INDEX.is_file(),
            "account_history": history, "cloud_key_configured": configured}
