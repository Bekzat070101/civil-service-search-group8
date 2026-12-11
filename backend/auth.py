"""Provisioned accounts with scrypt passwords and revocable MySQL sessions."""

from contextlib import closing
from hashlib import scrypt, sha256
import os
import secrets
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from mysql.connector import Error
from pydantic import BaseModel, Field

from database.mysql_positions import connect


COOKIE = "zx_session"
SESSION_HOURS = 12
router = APIRouter(prefix="/api/account")
attempt_lock = Lock()
attempt_window = -1
attempts = {}


class Login(BaseModel):
    account: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{2,63}$")
    password: str = Field(min_length=1, max_length=256)


def password_digest(password, salt):
    return salt + scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=1, maxmem=64*1024*1024, dklen=32)


def token_digest(token):
    return sha256(token.encode("utf-8")).digest()


def same_site(request):
    if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
        raise HTTPException(403, "请从本站操作")


def limit_login(request):
    global attempt_window
    peer = request.client.host if request.client else "unknown"
    window = int(monotonic() // 60)
    with attempt_lock:
        if window != attempt_window:
            attempts.clear()
            attempt_window = window
        if len(attempts) >= 120 or attempts.get(peer, 0) >= 12:
            raise HTTPException(429, "登录尝试过于频繁，请稍后重试")
        attempts[peer] = attempts.get(peer, 0) + 1


def account_for_session(token):
    if not token or len(token) != 43:
        return None
    try:
        with closing(connect()) as db, closing(db.cursor()) as cursor:
            cursor.execute("SELECT 账号 FROM 登录会话 WHERE 令牌散列 = %s AND 到期时间 > UTC_TIMESTAMP()",
                           (token_digest(token),))
            row = cursor.fetchone()
            return row[0] if row else None
    except Error as error:
        raise HTTPException(503, "账号服务暂不可用") from error


@router.post("/login")
def login(body: Login, request: Request, response: Response,
          existing: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    same_site(request)
    limit_login(request)
    try:
        with closing(connect()) as db, closing(db.cursor()) as cursor:
            cursor.execute("SELECT 密码散列 FROM 登录账号 WHERE 账号 = %s FOR UPDATE", (body.account,))
            row = cursor.fetchone()
            expected = bytes(row[0]) if row else bytes(48)
            matches = secrets.compare_digest(expected, password_digest(body.password, expected[:16]))
            if not row or not matches:
                raise HTTPException(401, "账号或密码错误")
            token = secrets.token_urlsafe(32)
            cursor.execute("DELETE FROM 登录会话 WHERE 到期时间 <= UTC_TIMESTAMP()")
            if existing and len(existing) == 43:
                cursor.execute("DELETE FROM 登录会话 WHERE 令牌散列 = %s", (token_digest(existing),))
            cursor.execute("INSERT INTO 登录会话 VALUES (%s, %s, UTC_TIMESTAMP() + INTERVAL 12 HOUR)",
                           (token_digest(token), body.account))
            db.commit()
    except Error as error:
        raise HTTPException(503, "账号服务暂不可用") from error
    response.set_cookie(COOKIE, token, max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict",
                        secure=os.getenv("GROUP8_COOKIE_SECURE", "1") != "0")
    return {"account": body.account}


@router.post("/logout")
def logout(request: Request, response: Response, token: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    same_site(request)
    if token and len(token) == 43:
        try:
            with closing(connect()) as db, closing(db.cursor()) as cursor:
                cursor.execute("DELETE FROM 登录会话 WHERE 令牌散列 = %s", (token_digest(token),))
                db.commit()
        except Error as error:
            raise HTTPException(503, "账号服务暂不可用") from error
    response.delete_cookie(COOKIE, httponly=True, samesite="strict",
                           secure=os.getenv("GROUP8_COOKIE_SECURE", "1") != "0")
    return {"status": "signed_out"}
