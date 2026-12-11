"""Apply approved schema changes to an existing development database."""

from contextlib import closing

from mysql.connector import Error

from database.mysql_positions import connect


def migrate(connection):
    with closing(connection.cursor()) as cursor:
        cursor.execute("SELECT DATABASE()")
        if cursor.fetchone()[0] == "公务员报考_第8组":
            raise ValueError("迁移仅适用于工程开发库")
        cursor.execute("""
            SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE()
              AND TABLE_NAME IN ('职位', '公文', '职位公文', '专业', '资格专业', '资格专业要求')
            ORDER BY TABLE_NAME, ORDINAL_POSITION
        """)
        ordered_columns = cursor.fetchall()
        columns = set(ordered_columns)
        if not {("职位", "职位代码"), ("职位", "用人部门"), ("公文", "URL"), ("职位公文", "工作表")} <= columns:
            raise ValueError("目标库缺少工程职位或公文关系，请先检查连接配置")
        old_checksum = ("公文", "归档SHA256") in columns
        new_checksum = ("公文", "文件校验值") in columns
        if old_checksum == new_checksum:
            raise ValueError("公文表的校验值列与预期结构不符")
        old_major_link = ("资格专业", "专业代码") in columns
        new_major_link = ("资格专业要求", "专业代码") in columns
        if old_major_link == new_major_link:
            raise ValueError("请核对资格专业要求表。开发库应只有新旧表中的一个。")
        old_source_row = ("职位公文", "源行号") in columns

        directory_url = ("专业", "目录来源URL") in columns

        changes = []
        if ("职位", "考试项目") in columns:
            cursor.execute("SELECT 1 FROM 职位 WHERE 考试项目 IS NOT NULL AND TRIM(考试项目) <> '' LIMIT 1")
            if cursor.fetchone():
                raise ValueError("考试项目仍有内容，须先人工确认处置再迁移")
            changes.append("DROP COLUMN 考试项目")
        position_columns = [column for table, column in ordered_columns if table == "职位"]
        classification_position = position_columns.index("用人部门") + 1
        classification = ("职位类别", "职位层级")
        if position_columns[classification_position:classification_position + 2] != list(classification):
            for name, predecessor in zip(classification, ("用人部门", "职位类别"), strict=True):
                operation = "MODIFY" if ("职位", name) in columns else "ADD"
                changes.append(f"{operation} COLUMN {name} VARCHAR(64) AFTER {predecessor}")
        if changes:
            cursor.execute("ALTER TABLE 职位 " + ", ".join(changes))
        if old_checksum:
            cursor.execute("""
                ALTER TABLE 公文 CHANGE COLUMN 归档SHA256 文件校验值
                CHAR(64) CHARACTER SET ascii COLLATE ascii_bin COMMENT '归档文件的 SHA-256 十六进制值'
            """)
        if old_major_link:
            cursor.execute("RENAME TABLE 资格专业 TO 资格专业要求")
        if old_source_row:
            cursor.execute("ALTER TABLE 职位公文 DROP COLUMN 源行号")
        if directory_url:
            cursor.execute("ALTER TABLE 专业 DROP COLUMN 目录来源URL")
    return bool(changes or old_checksum or old_major_link or old_source_row or directory_url)


def main():
    try:
        with closing(connect()) as connection:
            changed = migrate(connection)
    except (Error, ValueError) as error:
        raise SystemExit(f"迁移失败：{error}") from error
    print("数据库结构迁移完成。" if changed else "数据库已采用目标结构。")


if __name__ == "__main__":
    main()
