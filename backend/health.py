"""Readiness checks for the services required by the two search pages."""

from contextlib import closing
import os

from mysql.connector import Error

from backend.positions import SNAPSHOT
from database.mysql_positions import connect
from retrieval.search import INDEX


def readiness():
    if os.getenv("GROUP8_SOURCE") == "snapshot":
        positions = SNAPSHOT.is_file()
    else:
        try:
            with closing(connect()) as db, closing(db.cursor()) as cursor:
                cursor.execute("SELECT 1 FROM 职位 LIMIT 1")
                positions = cursor.fetchone() is not None
        except (Error, ValueError):
            positions = False
    return {"positions": positions, "documents": INDEX.is_file()}
