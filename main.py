import json, requests, os, statistics
from urllib.parse import unquote
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List
from database import (
    get_or_create_user, add_balance, get_user, get_leaderboard,
    get_user_tasks_status, mark_task_completed, is_task_completed,
    mark_suspicious, reset_suspicious,
)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
CHANNEL_USERNAME = "zxx42"

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")

# === НАСТРОЙКИ АНТИЧИТА ===
MAX_TAPS_PER_SECOND = 25       # физический лимит человека
MIN_TIME_SPREAD_MS = 5         # минимальное std отклонение интервалов
MIN_COORD_SPREAD_PX = 15       # минимальный разброс координат
MAX_BATCH_SIZE = 30            # максимум кликов в одном пакете

def validate_telegram_init(init_data: str) -> dict:
    if not init_data:
        return {"id": 12345, "username": "TestUser"}
    try:
        params = dict(x.split("=", 1) for x in init_data.split("&") if "=" in x)
        user_json = params.get("user", "{}")
        return json.loads(unquote(user_json))
    except Exception as e:
        print(f"Ошибка парсинга: {e}")
        return {"id": 12345, "username": "TestUser"}

def check_subscription(user_id: int) -> bool:
    try:
        url = f"https://api.telegram.org/bot{BOT_TOKEN}/getChatMember"
        resp = requests.get(url, params={"chat_id": f"@{CHANNEL_USERNAME}", "user_id": user_id}, timeout=5)
        data = resp.json()
        if not data.get("ok"):
            return False
        return data["result"]["status"] in ("creator", "administrator", "member")
    except Exception as e:
        print(f"Ошибка проверки подписки: {e}")
        return False

def analyze_taps(taps: List[dict]) -> bool:
    """Возвращает True если паттерн кликов подозрительный."""
    if len(taps) < 3:
        return False

    # 1. Проверка isTrusted
    untrusted = sum(1 for t in taps if not t.get("trusted", True))
    if untrusted > len(taps) * 0.3:
        return True

    # 2. Проверка координат — все клики в одной точке?
    xs = [t.get("x", 0) for t in taps]
    ys = [t.get("y", 0) for t in taps]
    try:
        x_spread = statistics.pstdev(xs) if len(xs) > 1 else 0
        y_spread = statistics.pstdev(ys) if len(ys) > 1 else 0
    except Exception:
        x_spread, y_spread = 100, 100
    if x_spread < MIN_COORD_SPREAD_PX and y_spread < MIN_COORD_SPREAD_PX:
        return True

    # 3. Проверка интервалов — слишком регулярные?
    times = sorted([t.get("time", 0) for t in taps])
    intervals = [times[i+1] - times[i] for i in range(len(times)-1) if times[i+1] > times[i]]
    if len(intervals) >= 3:
        try:
            interval_spread = statistics.pstdev(intervals)
            if interval_spread < MIN_TIME_SPREAD_MS:
                return True
        except Exception:
            pass

    # 4. Проверка скорости
    if len(times) >= 2:
        duration_sec = (times[-1] - times[0]) / 1000.0
        if duration_sec > 0:
            cps = len(taps) / duration_sec
            if cps > MAX_TAPS_PER_SECOND:
                return True

    return False

class TapRequest(BaseModel):
    taps: List[dict]
    init_data: str

class TaskRequest(BaseModel):
    task_id: int
    init_data: str

@app.get("/")
def index():
    return FileResponse("static/index.html")

@app.post("/api/tap")
def tap(req: TapRequest):
    user = validate_telegram_init(req.init_data)
    user_id = user["id"]
    get_or_create_user(user_id, user.get("username", "Аноним"))

    # Ограничиваем размер батча
    taps = req.taps[:MAX_BATCH_SIZE]
    if not taps:
        return {"balance": get_user(user_id)["balance"], "suspicious": False}

    # Анализируем паттерн
    suspicious = analyze_taps(taps)
    if suspicious:
        mark_suspicious(user_id)
        # Читерам не начисляем клики!
        return {"balance": get_user(user_id)["balance"], "suspicious": True}
    else:
        reset_suspicious(user_id)

    add_balance(user_id, len(taps))
    user_data = get_user(user_id)
    return {"balance": user_data["balance"], "suspicious": user_data.get("is_suspicious", False)}

@app.post("/api/task/complete")
def complete_task(req: TaskRequest):
    user = validate_telegram_init(req.init_data)
    user_id = user["id"]
    get_or_create_user(user_id, user.get("username", "Аноним"))

    if is_task_completed(user_id, req.task_id):
        return {"balance": get_user(user_id)["balance"], "reward": 0, "already_done": True}

    tasks = {t["id"]: t for t in get_user_tasks_status(user_id)}
    if req.task_id not in tasks:
        raise HTTPException(404, "Task not found")

    task = tasks[req.task_id]
    if task["type"] == "subscribe":
        if not check_subscription(user_id):
            return {"balance": get_user(user_id)["balance"], "reward": 0, "error": "Ты не подписан на канал"}

    add_balance(user_id, task["reward"])
    mark_task_completed(user_id, req.task_id)
    return {"balance": get_user(user_id)["balance"], "reward": task["reward"]}

@app.get("/api/leaderboard")
def leaderboard():
    return get_leaderboard()

@app.get("/api/tasks")
def tasks(init_data: str = ""):
    user = validate_telegram_init(init_data)
    get_or_create_user(user["id"], user.get("username", "Аноним"))
    return get_user_tasks_status(user["id"])

@app.post("/api/me")
def me(init_data: str = ""):
    user = validate_telegram_init(init_data)
    get_or_create_user(user["id"], user.get("username", "Аноним"))
    return get_user(user["id"])
