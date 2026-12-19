"""Account-scoped history. One committed row per completed question and answer."""
import json
from contextlib import closing, contextmanager
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from mysql.connector import Error, IntegrityError
from pydantic import BaseModel, Field

from backend.auth import COOKIE, account_for_session, same_site
from backend.chat import Question
from backend.policy_tools import Citation
from database.mysql_positions import connect

router = APIRouter(prefix="/api/conversations")
CONFLICT = "会话已更新，请重新打开历史会话。"


class PositionLinks(BaseModel):
    filters: dict[str, str | int] = Field(max_length=16)
    favorites: bool
    keys: list[tuple[str, str, str]] = Field(max_length=10)
    start: int = Field(ge=0, le=32000)
    length: int = Field(ge=1, le=32000)


class CompletedTurn(BaseModel):
    citations: list[Citation] = Field(default_factory=list, max_length=12)
    positions: list[PositionLinks] = Field(default_factory=list, max_length=4)
    question: Question
    answer: str = Field(min_length=1, max_length=32000)
    version: int = Field(ge=0)
    replace: bool = False


def owner(request: Request):
    same_site(request)
    account = account_for_session(request.cookies.get(COOKIE))
    if not account or request.headers.get("x-active-account", account) != account:
        raise HTTPException(401, "登录状态已变化，请刷新页面。")
    return account


@contextmanager
def transaction():
    try:
        with closing(connect()) as db, closing(db.cursor(dictionary=True, buffered=True)) as cursor:
            yield cursor
            db.commit()
    except IntegrityError:
        raise HTTPException(409, CONFLICT)
    except Error:
        raise HTTPException(503, "会话存储暂不可用，请稍后重试。")


@router.get("")
def conversations(account: str = Depends(owner)):
    with transaction() as cursor:
        cursor.execute("""SELECT 会话ID AS id, 标题 AS title, 轮数 AS count, 版本 AS version,
                                 DATE_FORMAT(更新时间, '%Y-%m-%dT%H:%i:%S.%fZ') AS updated
                          FROM AI会话 WHERE 账号=%s ORDER BY 更新时间 DESC""", (account,))
        return cursor.fetchall()


@router.get("/{chat_id}")
def read_chat(chat_id: UUID, account: str = Depends(owner)):
    with transaction() as cursor:
        cursor.execute("""SELECT 版本 AS version, 问题 AS question, 回答 AS answer, 查询结果 AS links, 引用 AS citations
                          FROM AI会话 JOIN AI问答 USING (会话ID)
                          LEFT JOIN AI职位引用 USING (会话ID, 轮次)
                          LEFT JOIN AI政策引用 USING (会话ID, 轮次)
                          WHERE 会话ID=%s AND 账号=%s ORDER BY 轮次""", (str(chat_id), account))
        rows = cursor.fetchall()
        if not rows:
            raise HTTPException(404, "找不到这段会话。")
        return {"version": rows[0]["version"],
                "turns": [dict(question=row["question"], answer=row["answer"],
                               positions=json.loads(row["links"] or "[]"),
                               citations=json.loads(row["citations"] or "[]")) for row in rows]}


@router.put("/{chat_id}")
def save_turn(chat_id: UUID, turn: CompletedTurn, account: str = Depends(owner)):
    key = str(chat_id)
    with transaction() as cursor:
        if turn.version == 0:
            if turn.replace:
                raise HTTPException(409, CONFLICT)
            title = " ".join(turn.question.split())[:80]
            cursor.execute("INSERT INTO AI会话 VALUES (%s,%s,%s,UTC_TIMESTAMP(6),1,1)",
                           (key, account, title))
            number = 1
        else:
            cursor.execute("SELECT 轮数, 版本 FROM AI会话 WHERE 会话ID=%s AND 账号=%s FOR UPDATE",
                           (key, account))
            current = cursor.fetchone()
            if not current:
                raise HTTPException(404, "找不到这段会话。")
            if current["版本"] != turn.version:
                raise HTTPException(409, CONFLICT)
            number = current["轮数"] if turn.replace else current["轮数"] + 1
            cursor.execute("""UPDATE AI会话 SET 版本=版本+1, 轮数=%s, 更新时间=UTC_TIMESTAMP(6)
                              WHERE 会话ID=%s AND 账号=%s""", (number, key, account))
        if turn.replace:
            cursor.execute("SELECT 问题 FROM AI问答 WHERE 会话ID=%s AND 轮次=%s", (key, number))
            if cursor.fetchone()["问题"] != turn.question:
                raise HTTPException(409, CONFLICT)
            cursor.execute("UPDATE AI问答 SET 回答=%s WHERE 会话ID=%s AND 轮次=%s",
                           (turn.answer, key, number))
        else:
            cursor.execute("INSERT INTO AI问答 VALUES (%s,%s,%s,%s)", (key, number, turn.question, turn.answer))
        if turn.replace:
            cursor.execute("DELETE FROM AI职位引用 WHERE 会话ID=%s AND 轮次=%s", (key, number))
            cursor.execute("DELETE FROM AI政策引用 WHERE 会话ID=%s AND 轮次=%s", (key, number))
        if turn.citations:
            citations = json.dumps([item.model_dump() for item in turn.citations], ensure_ascii=False)
            cursor.execute("INSERT INTO AI政策引用 VALUES (%s,%s,%s)", (key, number, citations))
        if turn.positions:
            links = json.dumps([item.model_dump() for item in turn.positions], ensure_ascii=False)
            if len(links) > 64000:
                raise HTTPException(422, "职位引用过长。")
            cursor.execute("INSERT INTO AI职位引用 VALUES (%s,%s,%s)", (key, number, links))
    return {"version": turn.version + 1}


@router.delete("/{chat_id}", status_code=204)
def delete_chat(chat_id: UUID, version: int, account: str = Depends(owner)):
    with transaction() as cursor:
        cursor.execute("DELETE FROM AI会话 WHERE 会话ID=%s AND 账号=%s AND 版本=%s",
                       (str(chat_id), account, version))
        if not cursor.rowcount:
            raise HTTPException(409, CONFLICT)
