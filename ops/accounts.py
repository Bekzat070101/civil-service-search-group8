"""Create an account or reset its password from the deployment console."""

import argparse
from contextlib import closing
from getpass import getpass
import secrets

from backend.auth import Login, password_digest
from database.mysql_positions import connect


def set_password(account, password):
    Login(account=account, password=password)
    if len(password) < 12:
        raise ValueError("密码至少需要 12 个字符")
    digest = password_digest(password, secrets.token_bytes(16))
    with closing(connect()) as db, closing(db.cursor()) as cursor:
        cursor.execute("""
            INSERT INTO 登录账号 (账号, 密码散列) VALUES (%s, %s) AS new
            ON DUPLICATE KEY UPDATE 密码散列 = new.密码散列
        """, (account, digest))
        cursor.execute("DELETE FROM 登录会话 WHERE 账号 = %s", (account,))
        db.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("account")
    args = parser.parse_args()
    password = getpass("密码 ")
    if password != getpass("再次输入密码 "):
        parser.error("两次密码不一致")
    set_password(args.account, password)
    print("密码已写入，旧会话已撤销。")


if __name__ == "__main__":
    main()
