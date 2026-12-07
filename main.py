import json, requests, os, statistics, secrets
from urllib.parse import unquote
from datetime import datetime, timedelta
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional
from database import (
    get_or_create_user, get_user, add_balance, get_leaderboard,
    get_tournament_leaderboard, get_user_tasks_status, mark_task_completed,
    is_task_completed, mark_suspicious, reset_suspicious,
    get_tournament_settings, start_tournament, stop_tournament, is_tournament_active,
    ban_user, unban_user, reset_user_balance, reset_tournament_balance,
    get_admin_stats, get_all_users, is_user_banned,
    create_verification_challenge, get_active_challenge, submit_verification_answer,
)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
CHANNEL_USERNAME = "zxx42"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")

admin_sessions = {}

# === МЯГКИЙ АНТИЧИТ ===
MAX_TAPS_PER_SECOND = 50
MIN_TIME_SPREAD_MS = 0.3
MIN_COORD_SPREAD_PX = 1
MAX_BATCH_SIZE = 30
SUSPICIOUS_THRESHOLD = 20

def validate_telegram_init(init_data: str) -> dict:
    if not init_data:
        return {"id": 12345, "username": "TestUser"}
    try:
        params = dict(x.split("=", 1) for x in init_data.split("&") if "=" in x)
        user_json = params.get("user", "{}")
        user = json.loads(unquote(user_json))
        return user
    except Exception as e:
        print(f"Ошибка парсинга initData: {e}")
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
    if len(taps) < 10:
        return False
    
    untrusted = sum(1 for t in taps if not t.get("trusted", True))
    if untrusted > len(taps) * 0.7:
        print(f"Античит: {untrusted}/{len(taps)} кликов не доверенные")
        return True
    
    xs = [t.get("x", 0) for t in taps]
    ys = [t.get("y", 0) for t in taps]
    try:
        x_spread = statistics.pstdev(xs) if len(xs) > 1 else 0
        y_spread = statistics.pstdev(ys) if len(ys) > 1 else 0
    except Exception:
        x_spread, y_spread = 100, 100
    
    if x_spread < 1 and y_spread < 1:
        print(f"Античит: координаты слишком точные x={x_spread:.2f}, y={y_spread:.2f}")
        return True
    
    times = sorted([t.get("time", 0) for t in taps])
    intervals = [times[i+1] - times[i] for i in range(len(times)-1) if times[i+1] > times[i]]
    if len(intervals) >= 10:
        try:
            interval_spread = statistics.pstdev(intervals)
            if interval_spread < 0.3:
                print(f"Античит: интервалы слишком ровные std={interval_spread:.3f}мс")
                return True
        except Exception:
            pass
    
    if len(times) >= 2:
        duration_sec = (times[-1] - times[0]) / 1000.0
        if duration_sec > 0.1:
            cps = len(taps) / duration_sec
            if cps > MAX_TAPS_PER_SECOND:
                print(f"Античит: скорость {cps:.1f} кликов/сек")
                return True
    
    return False

# === МОДЕЛИ ===

class TapRequest(BaseModel):
    taps: List[dict]
    init_data: str

class TaskRequest(BaseModel):
    task_id: int
    init_data: str

class AdminLogin(BaseModel):
    password: str

class AdminAction(BaseModel):
    action: str
    user_id: Optional[int] = None
    duration_hours: Optional[int] = None
    amount: Optional[int] = None
    password: str

# === ЭНДПОИНТЫ ===

@app.get("/")
def index():
    return FileResponse("static/index.html")

@app.get("/admin")
def admin_page():
    return FileResponse("static/admin.html")

@app.post("/api/admin/login")
def admin_login(req: AdminLogin):
    if req.password == ADMIN_PASSWORD:
        session_id = secrets.token_hex(32)
        admin_sessions[session_id] = datetime.utcnow() + timedelta(hours=2)
        return {"success": True, "session": session_id}
    raise HTTPException(401, "Неверный пароль")

@app.post("/api/admin/action")
def admin_action(req: AdminAction):
    if req.password != ADMIN_PASSWORD:
        raise HTTPException(401, "Неверный пароль")
    
    if req.action == "start_tournament":
        start_tournament(req.duration_hours or 72)
        return {"success": True, "message": "Турнир запущен"}
    elif req.action == "stop_tournament":
        stop_tournament()
        return {"success": True, "message": "Турнир остановлен"}
    elif req.action == "reset_tournament":
        reset_tournament_balance()
        return {"success": True, "message": "Турнирные счетчики сброшены"}
    elif req.action == "ban" and req.user_id:
        ban_user(req.user_id)
        return {"success": True, "message": "Пользователь забанен"}
    elif req.action == "unban" and req.user_id:
        unban_user(req.user_id)
        return {"success": True, "message": "Пользователь разбанен"}
    elif req.action == "reset_user" and req.user_id:
        reset_user_balance(req.user_id)
        return {"success": True, "message": "Баланс сброшен"}
    elif req.action == "remove_suspicious" and req.user_id:
        from database import supabase
        supabase.table('users').update({
            'is_suspicious': False,
            'suspicious_count': 0
        }).eq('id', req.user_id).execute()
        return {"success": True, "message": "Подозрение снято"}
    elif req.action == "add_balance" and req.user_id:
        amount = req.amount if req.amount else 0
        if amount <= 0:
            return {"success": False, "message": "Сумма должна быть больше 0"}
        from database import supabase
        user = get_user(req.user_id)
        if not user:
            return {"success": False, "message": "Пользователь не найден"}
        new_balance = user['balance'] + amount
        supabase.table('users').update({'balance': new_balance}).eq('id', req.user_id).execute()
        return {"success": True, "message": f"Начислено {amount} T. Новый баланс: {new_balance}"}
    elif req.action == "verify_user" and req.user_id:
        challenge = create_verification_challenge(req.user_id)
        return {"success": True, "message": f"Проверка отправлена: {challenge['question']}", "question": challenge['question']}
    elif req.action == "stats":
        return {"success": True, "data": get_admin_stats()}
    elif req.action == "users":
        return {"success": True, "data": get_all_users()}
    
    raise HTTPException(400, "Неизвестное действие")

@app.get("/api/tournament/status")
def tournament_status():
    return get_tournament_settings()

@app.get("/api/verification/check")
def check_verification(init_data: str = ""):
    user = validate_telegram_init(init_data)
    user_id = user["id"]
    challenge = get_active_challenge(user_id)
    if challenge:
        return {"has_challenge": True, "question": challenge['question']}
    return {"has_challenge": False}

@app.post("/api/verification/submit")
def submit_verification(req: dict):
    init_data = req.get("init_data", "")
    answer = req.get("answer")
    
    if answer is None:
        raise HTTPException(400, "Missing answer")
    
    user = validate_telegram_init(init_data)
    user_id = user["id"]
    
    result = submit_verification_answer(user_id, int(answer))
    return result

@app.post("/api/tap")
def tap(req: TapRequest):
    user = validate_telegram_init(req.init_data)
    user_id = user["id"]
    get_or_create_user(user_id, user.get("username", "Аноним"))
    
    if is_user_banned(user_id):
        return {"balance": 0, "banned": True, "message": "Вы забанены"}
    
    # Проверяем, есть ли активная проверка
    challenge = get_active_challenge(user_id)
    if challenge:
        return {"balance": get_user(user_id)["balance"], "has_challenge": True}
    
    taps = req.taps[:MAX_BATCH_SIZE]
    if not taps:
        user_data = get_user(user_id)
        return {"balance": user_data["balance"], "suspicious": False}
    
    suspicious = analyze_taps(taps)
    
    user_data = get_user(user_id)
    current_suspicious_count = user_data.get('suspicious_count', 0) if user_data else 0
    
    if suspicious:
        new_count = current_suspicious_count + 1
        from database import supabase
        supabase.table('users').update({'suspicious_count': new_count}).eq('id', user_id).execute()
        print(f"Пользователь {user_id}: подозрительный пакет #{new_count}")
        
        if new_count >= SUSPICIOUS_THRESHOLD:
            supabase.table('users').update({'is_suspicious': True}).eq('id', user_id).execute()
            print(f"Пользователь {user_id} ПОМЕЧЕН как подозрительный")
            return {"balance": user_data["balance"], "suspicious": True}
        
        return {"balance": user_data["balance"], "suspicious": False, "warning": f"Подозрительная активность ({new_count}/{SUSPICIOUS_THRESHOLD})"}
    else:
        if current_suspicious_count > 0:
            from database import supabase
            supabase.table('users').update({'suspicious_count': 0}).eq('id', user_id).execute()
    
    tournament_active = is_tournament_active()
    add_balance(user_id, len(taps), tournament_amount=len(taps) if tournament_active else 0)
    
    user_data = get_user(user_id)
    return {
        "balance": user_data["balance"],
        "tournament_balance": user_data.get("tournament_balance", 0),
        "tournament_active": tournament_active,
        "suspicious": user_data.get("is_suspicious", False)
    }

@app.post("/api/task/complete")
def complete_task(req: TaskRequest):
    user = validate_telegram_init(req.init_data)
    user_id = user["id"]
    get_or_create_user(user_id, user.get("username", "Аноним"))
    
    if is_user_banned(user_id):
        return {"balance": 0, "error": "Вы забанены"}
    
    if is_task_completed(user_id, req.task_id):
        return {"balance": get_user(user_id)["balance"], "reward": 0, "already_done": True}
    
    tasks = {t["id"]: t for t in get_user_tasks_status(user_id)}
    if req.task_id not in tasks:
        raise HTTPException(404, "Task not found")
    
    task = tasks[req.task_id]
    if task["type"] == "subscribe":
        if not check_subscription(user_id):
            return {"balance": get_user(user_id)["balance"], "reward": 0, "error": "Ты не подписан на канал"}
    
    tournament_active = is_tournament_active()
    add_balance(user_id, task["reward"], tournament_amount=task["reward"] if tournament_active else 0)
    mark_task_completed(user_id, req.task_id)
    return {"balance": get_user(user_id)["balance"], "reward": task["reward"]}

@app.get("/api/leaderboard")
def leaderboard():
    try:
        tournament_active = is_tournament_active()
        if tournament_active:
            return {"tournament": True, "data": get_tournament_leaderboard()}
        return {"tournament": False, "data": get_leaderboard()}
    except Exception as e:
        print(f"Ошибка лидерборда: {e}")
        return {"tournament": False, "data": []}

@app.get("/api/tasks")
def tasks(init_data: str = ""):
    user = validate_telegram_init(init_data)
    get_or_create_user(user["id"], user.get("username", "Аноним"))
    return get_user_tasks_status(user["id"])

@app.post("/api/me")
def me(init_data: str = ""):
    user = validate_telegram_init(init_data)
    user_id = user["id"]
    get_or_create_user(user_id, user.get("username", "Аноним"))
    user_data = get_user(user_id)
    if not user_data:
        return {"balance": 0, "tournament_balance": 0, "is_suspicious": False, "is_banned": False, "tournament_active": False}
    return {
        "balance": user_data.get("balance", 0),
        "tournament_balance": user_data.get("tournament_balance", 0),
        "is_suspicious": user_data.get("is_suspicious", False),
        "is_banned": user_data.get("is_banned", False),
        "tournament_active": is_tournament_active()
    }
