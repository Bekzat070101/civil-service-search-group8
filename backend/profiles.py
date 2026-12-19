"""Profile API for the locally provisioned acceptance accounts."""

from contextlib import closing
import json
import os
import secrets
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from mysql.connector import Error, IntegrityError
from pydantic import BaseModel, ConfigDict, Field

from database.mysql_positions import connect
from backend.auth import COOKIE, account_for_session, same_site

router = APIRouter(prefix="/api/profile")
bearer = HTTPBearer(auto_error=False)


class Major(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    level: str = Field(min_length=1, max_length=32)
    code: str = Field(pattern=r"^[0-9A-Za-z]{1,32}$")


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    display_name: str | None = Field(None, max_length=128)
    degree: str | None = Field(None, max_length=64)
    preferred_region: str | None = Field(None, max_length=255)
    interests: str | None = Field(None, max_length=1000)
    majors: list[Major] = Field(default_factory=list, max_length=30)


class ProfileUpdate(Profile):
    expected: Profile | None = None


def current_account(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
                    session: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    if session:
        account = account_for_session(session)
        if account:
            return account
    configured = json.loads(os.getenv("GROUP8_PROFILE_TOKENS", "{}"))
    if not credentials:
        raise HTTPException(401, "请先登录")
    for account, token in configured.items():
        if token and secrets.compare_digest(credentials.credentials.encode(), token.encode()):
            return account
    raise HTTPException(401, "验收令牌无效")


@router.get("/catalog")
def get_catalog(account: Annotated[str, Depends(current_account)]):
    return major_catalog()


def major_catalog():
    try:
        with closing(connect()) as db, closing(db.cursor(dictionary=True)) as cursor:
            cursor.execute("SELECT 学历层次 AS level, 专业代码 AS code, 专业名称 AS name FROM 专业 ORDER BY 1, 2")
            return cursor.fetchall()
    except Error as error:
        raise HTTPException(503, "专业目录暂时无法读取") from error


@router.get("")
def get_profile(account: Annotated[str, Depends(current_account)]):
    try:
        with closing(connect()) as db, closing(db.cursor(dictionary=True, buffered=True)) as cursor:
            cursor.execute("""
                SELECT 称呼 AS display_name, 最高学历 AS degree, 意向地区 AS preferred_region,
                       岗位兴趣 AS interests FROM 用户 WHERE 账号 = %s
            """, (account,))
            profile = cursor.fetchone()
            if profile is None:
                raise HTTPException(404, "尚未保存资料")
            cursor.execute("SELECT 专业学历层次 AS level, 专业代码 AS code FROM 用户专业 WHERE 账号 = %s ORDER BY 1, 2",
                           (account,))
            profile["majors"] = cursor.fetchall()
            return profile
    except Error as error:
        raise HTTPException(503, "资料暂时无法读取") from error


@router.put("")
def save_profile(profile: ProfileUpdate, request: Request, account: Annotated[str, Depends(current_account)]):
    same_site(request)
    if request.headers.get("x-active-account", account) != account:
        raise HTTPException(401, "账号已切换，请刷新页面")
    try:
        with closing(connect()) as db, closing(db.cursor()) as cursor:
            try:
                expected = getattr(profile, "expected", None)
                if expected is not None:
                    cursor.execute("SELECT 称呼,最高学历,意向地区,岗位兴趣 FROM 用户 WHERE 账号=%s FOR UPDATE", (account,))
                    current = cursor.fetchone() or (None, None, None, None)
                    cursor.execute("SELECT 专业学历层次,专业代码 FROM 用户专业 WHERE 账号=%s ORDER BY 1,2 FOR UPDATE", (account,))
                    majors = cursor.fetchall()
                    if (current != (expected.display_name, expected.degree, expected.preferred_region, expected.interests)
                            or majors != [(m.level, m.code) for m in expected.majors]):
                        raise HTTPException(409, "资料已变化，请重新确认")
                cursor.execute("""
                    INSERT INTO 用户 (账号, 称呼, 最高学历, 意向地区, 岗位兴趣) VALUES (%s, %s, %s, %s, %s) AS new
                    ON DUPLICATE KEY UPDATE 称呼 = new.称呼, 最高学历 = new.最高学历,
                                            意向地区 = new.意向地区, 岗位兴趣 = new.岗位兴趣
                """, (account, profile.display_name, profile.degree, profile.preferred_region, profile.interests))
                cursor.execute("DELETE FROM 用户专业 WHERE 账号 = %s", (account,))
                keys = sorted({(major.level, major.code) for major in profile.majors})
                if keys:
                    cursor.executemany("INSERT INTO 用户专业 VALUES (%s, %s, %s)",
                                       [(account, *key) for key in keys])
                db.commit()
            except BaseException:
                db.rollback()
                raise
    except IntegrityError as error:
        raise HTTPException(422, "资料引用了未登记的专业") from error
    except Error as error:
        raise HTTPException(503, "资料暂时无法保存") from error
    return get_profile(account)
