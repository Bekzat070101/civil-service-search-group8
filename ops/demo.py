"""Windows local demo. Run from the project root with python -m ops.demo."""
import gzip
import hashlib
import shutil
import os
from pathlib import Path
import socket
import subprocess as sp
import sys
import time
import webbrowser

import httpx

from database.mysql_positions import connect
from retrieval.search import INDEX
from retrieval.services import RetrievalServices

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "data/runtime"
SAMPLE = ROOT / "database/sample"
HOST = "127.0.0.1"
WEB = "http://127.0.0.1:8058"
LOCAL = Path(os.environ["LOCALAPPDATA"])
DB = LOCAL / "ZhixiangGroup8/mysql"
MYSQL = ["--no-defaults", "--host=127.0.0.1", "--port=43337", "--user=root"]
children = {}


def listening(port):
    try:
        with socket.create_connection((HOST, port), timeout=0.5):
            return True
    except OSError:
        return False


def start(port, args, cwd=ROOT, **env):
    if listening(port):
        print(f"{port} 已在运行，检查服务")
        return
    log = RUN / f"demo-{port}.log"
    with log.open("ab") as output:
        proc = sp.Popen(args, cwd=cwd, env={**os.environ, **env}, stdin=sp.DEVNULL,
                        stdout=output, stderr=sp.STDOUT, creationflags=sp.CREATE_NO_WINDOW)
    children[port] = proc
    for _ in range(120):
        if proc.poll() is not None:
            break
        if listening(port):
            print(f"{port} 已启动")
            return
        time.sleep(0.25)
    raise RuntimeError(f"{port} 启动失败，查看 {log}")


def database():
    for command in ("mysqld", "mysql", "mysqladmin"):
        if not shutil.which(command):
            raise RuntimeError(f"未找到 {command}，请安装 MySQL Server 8.0 并将 bin 目录添加到 Path。")
    fresh = not listening(43337) and not DB.exists()
    if fresh:
        scripts = [ROOT / "database/schema.sql", ROOT / "database/auth.sql", SAMPLE / "seed.sql.gz"]
        sql = [p.read_bytes() for p in scripts]
        sql[-1] = gzip.decompress(sql[-1])
        print("首次创建独立本地测试库", DB)
        DB.parent.mkdir(parents=True, exist_ok=True)
        sp.run(["mysqld", "--no-defaults", "--initialize-insecure", f"--datadir={DB}",
                "--console"], check=True)
    start(43337, ["mysqld", "--no-defaults", f"--datadir={DB}", "--port=43337",
                  "--bind-address=127.0.0.1", "--mysqlx=OFF", "--console", "--secure-file-priv=NULL"])
    if fresh:
        if 43337 not in children or children[43337].poll() is not None:
            raise RuntimeError("数据库端口冲突，已取消导入")
        actual = sp.check_output(["mysql", *MYSQL, "--default-character-set=utf8mb4",
                                  "-Nr", "-e", "SELECT @@datadir"]).decode("utf-8").strip()
        if not actual or not DB.samefile(actual):
            raise RuntimeError("测试库路径不符，已取消导入")
        for script, content in zip(scripts, sql):
            print("导入", script.name)
            sp.run(["mysql", *MYSQL, "--default-character-set=utf8mb4"], input=content, check=True)
    with connect() as db, db.cursor() as cursor:
        cursor.execute("SHOW TABLES")
        if not {"职位收藏", "AI会话", "AI问答", "AI职位引用", "AI政策引用"}.issubset(row[0] for row in cursor.fetchall()):
            cursor.execute("SELECT @@datadir")
            if not DB.samefile(cursor.fetchone()[0]):
                raise RuntimeError("请先在外部数据库执行 database/auth.sql 更新收藏和会话表")
            sp.run(["mysql", *MYSQL, "--default-character-set=utf8mb4"],
                   input=(ROOT / "database/auth.sql").read_bytes(), check=True)
            db.commit()
        cursor.execute("SELECT COUNT(*) FROM 职位")
        print("MySQL 职位数", cursor.fetchone()[0])
        cursor.execute("SHOW TABLES")
        print("数据表", len(cursor.fetchall()), "张")


def models(client, port):
    for attempt in range(3):
        try:
            response = client.get(f"http://{HOST}:{port}/api/tags", timeout=45)
            if response.is_success:
                return response.json()["models"]
            reason = response.text[:250]
        except httpx.HTTPError as exc:
            reason = str(exc)
        time.sleep(1)
    raise RuntimeError(f"Ollama {port} 未就绪 {reason}")


def vectors(client):
    folder = RUN / "qdrant"
    digest = hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]
    store = LOCAL / "Temp" / f"zx-qdrant-{digest}"
    start(6333, [folder / "qdrant.exe"], folder, QDRANT__SERVICE__HOST=HOST,
          QDRANT__TELEMETRY_DISABLED="true", QDRANT__STORAGE__STORAGE_PATH=str(store / "db"),
          QDRANT__STORAGE__SNAPSHOTS_PATH=str(store / "snapshots"))
    start(11435, ["ollama", "serve"], OLLAMA_HOST="127.0.0.1:11435",
          OLLAMA_MODELS=str(RUN / "ollama/models"))
    models(client, 11435)
    service = RetrievalServices(client)
    if service.collection_for(INDEX.read_bytes()) != service.active_collection():
        raise RuntimeError("向量索引缺失或过期，保持服务运行并执行 python -m retrieval.build_vectors")
    print("向量模型和公文索引匹配")


def policy(client):
    start(11434, ["ollama", "serve"], OLLAMA_HOST="127.0.0.1:11434")
    if "qwen3:4b" not in [m["name"] for m in models(client, 11434)]:
        raise RuntimeError("缺少 qwen3:4b")
    print("问答模型已安装")


def main():
    RUN.mkdir(parents=True, exist_ok=True)
    if not INDEX.exists():
        INDEX.parent.mkdir(parents=True, exist_ok=True)
        INDEX.write_bytes(gzip.decompress((SAMPLE / "documents.json.gz").read_bytes()))
    os.environ.update(GROUP8_DB_HOST=HOST, GROUP8_DB_PORT="43337", GROUP8_DB_USER="root",
                      GROUP8_DB_PASSWORD="", GROUP8_DB_NAME="公务员报考_第8组_开发",
                      GROUP8_SOURCE="mysql", GROUP8_COOKIE_SECURE="0",
                      GROUP8_POLICY_OLLAMA_URL="http://127.0.0.1:11434", GROUP8_POLICY_MODEL="qwen3:4b",
                      GROUP8_QDRANT_URL="http://127.0.0.1:6333", GROUP8_OLLAMA_URL="http://127.0.0.1:11435",
                      GROUP8_EMBED_MODEL="qwen3-embedding:0.6b")
    database()
    with httpx.Client(trust_env=False, timeout=20) as client:
        for name, task in [("向量检索", vectors), ("政策问答", policy)]:
            if task is vectors and not (RUN / "qdrant/qdrant.exe").exists() and not listening(6333):
                print("未安装向量服务，可使用公文关键词检索。")
                continue
            if task is policy and not listening(11434) and not (Path.home() / ".ollama/models/manifests/registry.ollama.ai/library/qwen3/4b").exists():
                print("未配置问答模型，跳过 AI 问答。")
                continue
            try:
                task(client)
            except Exception as exc:
                print(f"警告：{name}未就绪，仍可查岗。{exc}")
        start(8058, [sys.executable, "-B", "-m", "uvicorn", "backend.app:app", "--host", HOST, "--port", "8058"])
        if client.get(WEB + "/api/account/state").status_code == 404:
            raise RuntimeError("8058 正在运行旧版本，请先回到旧启动窗口按回车退出，再重新启动。")
        print("健康检查", client.get(WEB + "/health/ready").json())
        for page in ("/", "/documents", "/profile"):
            client.get(WEB + page).raise_for_status()
        docs = client.get(WEB + "/api/documents", params=dict(
            project="中央机关及其直属机构2027年度考试录用公务员", q="报名", mode="keyword")).raise_for_status().json()
        if not docs["results"]:
            raise RuntimeError("未检索到报名公文")
        print("公文关键词检索通过")
        for degree, count in [("本科", 0), ("硕士", 1)]:
            result = client.get(WEB + "/api/positions", params=dict(
                keyword="200110011001", degree=degree, major="法律")).raise_for_status().json()
            print(result["source"], degree, "法律", len(result["jobs"]), "条")
            if result["source"] != "MySQL" or len(result["jobs"]) != count:
                raise RuntimeError("演示样例与预期不符，请确认 8058 端口和测试数据")
    print("网站", WEB, "  接口文档", WEB + "/docs")
    if "--check" not in sys.argv:
        webbrowser.open(WEB)
        if children:
            input("测试期间请保留此窗口。按回车停止本次启动的服务。")


def stop():
    for port, proc in reversed(children.items()):
        if proc.poll() is None:
            if port == 43337:
                sp.run(["mysqladmin", *MYSQL, "shutdown"], timeout=40, check=True)
            else:
                proc.terminate()
            proc.wait(timeout=30)


if __name__ == "__main__":
    try:
        main()
    finally:
        stop()
