from fastapi import FastAPI
from fastapi.responses import FileResponse
from workflow import Filters, ROOT, run_query

app = FastAPI(title="第 8 组 · 报考助手工程样例")


@app.get("/")
def index():
    return FileResponse(ROOT / "index.html")


@app.post("/api/search")
def search(filters: Filters):
    return run_query(filters)
