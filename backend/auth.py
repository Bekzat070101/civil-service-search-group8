"""Self-service accounts with scrypt passwords and revocable MySQL sessions."""

from contextlib import closing
from hashlib import scrypt, sha256
import os
import secrets
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from mysql.connector import Error, IntegrityError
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
    return authenticate(body, request, response, existing, register=False)


@router.post("/register", status_code=201)
def register_account(body: Login, request: Request, response: Response,
                     existing: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    if len(body.password) < 12:
        raise HTTPException(422, "密码至少需要 12 个字符")
    return authenticate(body, request, response, existing, register=True)


def authenticate(body, request, response, existing, *, register):
    same_site(request)
    limit_login(request)
    try:
        with closing(connect()) as db, closing(db.cursor()) as cursor:
            if register:
                cursor.execute("SELECT 1 FROM 用户 WHERE 账号 = %s", (body.account,))
                if cursor.fetchone():
                    raise HTTPException(409, "账号已被使用，请登录或更换账号")
                try:
                    cursor.execute("INSERT INTO 登录账号 (账号, 密码散列) VALUES (%s, %s)",
                                   (body.account, password_digest(body.password, secrets.token_bytes(16))))
                except IntegrityError as error:
                    if error.errno == 1062:
                        raise HTTPException(409, "账号已被使用，请登录或更换账号") from error
                    raise
            else:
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


class FavoriteChange(BaseModel):
    key: tuple[str, str, str, str]
    saved: bool


@router.get("/state")
def state(token: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    account = account_for_session(token)
    if not account:
        return {"account": None, "favorites": []}
    try:
        with closing(connect()) as db, closing(db.cursor()) as cursor:
            cursor.execute("SELECT 项目名称, 主招录机关地区, 主招录机关名称, 职位代码 FROM 职位收藏 WHERE 账号=%s", (account,))
            return {"account": account, "favorites": cursor.fetchall()}
    except Error as error:
        raise HTTPException(503, "收藏暂不可用，请检查数据库是否已更新") from error


@router.put("/favorite")
def change_favorite(body: FavoriteChange, request: Request,
                    token: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    same_site(request)
    account = account_for_session(token)
    if not account or request.headers.get("x-active-account") != account:
        raise HTTPException(401, "账号已切换或登录已过期，请刷新页面")
    if any(not item or len(item) > size for item, size in zip(body.key, (128, 64, 128, 32))):
        raise HTTPException(422, "职位标识无效")
    try:
        with closing(connect()) as db, closing(db.cursor()) as cursor:
            if body.saved:
                cursor.execute('''INSERT INTO 职位收藏 (账号, 项目名称, 主招录机关地区, 主招录机关名称, 职位代码)
                                  VALUES (%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE 账号=账号''',
                               (account, *body.key))
            else:
                cursor.execute('''DELETE FROM 职位收藏 WHERE 账号=%s AND 项目名称=%s AND 主招录机关地区=%s
                                  AND 主招录机关名称=%s AND 职位代码=%s''', (account, *body.key))
            db.commit()
    except IntegrityError as error:
        raise HTTPException(409, "职位或账号已变化，请刷新页面") from error
    except Error as error:
        raise HTTPException(503, "收藏更新失败，请重试") from error
    return {"saved": body.saved}
