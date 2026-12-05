import hmac, hashlib, json, requests, os
from urllib.parse import unquote
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from database import (
    init_db,
    get_or_create_user,
    add_balance,
    get_user,
    get_leaderboard,
    get_user_tasks_status,
    mark_task_completed,
    is_task_completed,
)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")

# 👇 УКАЖИ USERNAME СВОЕГО КАНАЛА БЕЗ @
CHANNEL_USERNAME = "zxx42"

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
init_db()


def validate_telegram_init(init_data: str) -> dict:
    print(f"DEBUG: Получен initData: {init_data[:50]}...")
    print(f"DEBUG: Токен из окружения: {BOT_TOKEN}")
    if not init_data: 
        print("DEBUG: initData пустой — возвращаю TestUser")
        return {"id": 12345, "username": "TestUser"}
    params = dict(x.split("=", 1) for x in init_data.split("&") if "=" in x)
    received_hash = params.get("hash")
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(params.items()) if k != "hash")
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calc_hash = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    print(f"DEBUG: received_hash={received_hash}")
    print(f"DEBUG: calc_hash={calc_hash}")
    if calc_hash != received_hash: 
        print("DEBUG: Хэши не совпадают — возвращаю TestUser")
        return {"id": 12345, "username": "TestUser"}
    return json.loads(unquote(params.get("user", "{}")))


def check_subscription(user_id: int) -> bool:
    """Проверка реальной подписки на канал через Telegram API"""
    try:
        url = f"https://api.telegram.org/bot{BOT_TOKEN}/getChatMember"
        resp = requests.get(
            url,
            params={"chat_id": f"@{CHANNEL_USERNAME}", "user_id": user_id},
            timeout=5,
        )
        data = resp.json()
        if not data.get("ok"):
            print("Ошибка API:", data)
            return False
        status = data["result"]["status"]
        return status in ("creator", "administrator", "member")
    except Exception as e:
        print(f"Ошибка проверки подписки: {e}")
        return False


class TapRequest(BaseModel):
    count: int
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
    get_or_create_user(user["id"], user.get("username", "Аноним"))
    count = max(1, min(req.count, 15))
    add_balance(user["id"], count)
    return {"balance": get_user(user["id"])["balance"]}


@app.post("/api/task/complete")
def complete_task(req: TaskRequest):
    user = validate_telegram_init(req.init_data)
    user_id = user["id"]
    get_or_create_user(user_id, user.get("username", "Аноним"))

    if is_task_completed(user_id, req.task_id):
        return {
            "balance": get_user(user_id)["balance"],
            "reward": 0,
            "already_done": True,
        }

    tasks = {t["id"]: t for t in get_user_tasks_status(user_id)}
    if req.task_id not in tasks:
        raise HTTPException(404, "Task not found")

    task = tasks[req.task_id]

    if task["type"] == "subscribe":
        if not check_subscription(user_id):
            return {
                "balance": get_user(user_id)["balance"],
                "reward": 0,
                "error": "Ты не подписан на канал",
            }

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
