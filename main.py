import hmac, hashlib, json, requests, os
from urllib.parse import unquote
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from database import (
    get_or_create_user,
    add_balance,
    get_user,
    get_leaderboard,
    get_user_tasks_status,
    mark_task_completed,
    is_task_completed,
    buy_upgrade,
)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
CHANNEL_USERNAME = "zxx42"

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")

# Система улучшений
UPGRADES = {
    2: {"power": 2, "cost": 1000, "name": "Уровень 2: +2 за тап"},
    3: {"power": 5, "cost": 5000, "name": "Уровень 3: +5 за тап"},
    4: {"power": 10, "cost": 25000, "name": "Уровень 4: +10 за тап"},
    5: {"power": 25, "cost": 100000, "name": "Уровень 5: +25 за тап"},
    6: {"power": 50, "cost": 500000, "name": "Уровень 6: +50 за тап"},
    7: {"power": 100, "cost": 2000000, "name": "Уровень 7: +100 за тап"},
}

def validate_telegram_init(init_data: str) -> dict:
    if not init_data: 
        return {"id": 12345, "username": "TestUser"}
    try:
        params = dict(x.split("=", 1) for x in init_data.split("&") if "=" in x)
        user_json = params.get("user", "{}")
        user = json.loads(unquote(user_json))
        return user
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

class UpgradeRequest(BaseModel):
    level: int
    init_data: str

@app.get("/")
def index(): 
    return FileResponse("static/index.html")

@app.post("/api/tap")
def tap(req: TapRequest):
    user = validate_telegram_init(req.init_data)
    get_or_create_user(user["id"], user.get("username", "Аноним"))
    user_data = get_user(user["id"])
    tap_power = user_data.get("tap_power", 1)
    count = max(1, min(req.count, 15))
    add_balance(user["id"], count * tap_power)
    return {"balance": get_user(user["id"])["balance"], "tap_power": tap_power}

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

@app.post("/api/upgrade")
def upgrade(req: UpgradeRequest):
    user = validate_telegram_init(req.init_data)
    user_id = user["id"]
    get_or_create_user(user_id, user.get("username", "Аноним"))
    
    if req.level not in UPGRADES:
        raise HTTPException(404, "Upgrade not found")
    
    upgrade_data = UPGRADES[req.level]
    success = buy_upgrade(user_id, req.level, upgrade_data["power"], upgrade_data["cost"])
    
    if not success:
        return {"success": False, "error": "Недостаточно монет или уровень уже куплен"}
    
    return {"success": True, "balance": get_user(user_id)["balance"], "tap_power": upgrade_data["power"]}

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
