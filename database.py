import sqlite3
from contextlib import contextmanager

DB_PATH = "app.db"


def init_db():
    with get_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, 
            username TEXT, 
            balance INTEGER DEFAULT 0
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY, 
            title TEXT, 
            reward INTEGER, 
            url TEXT, 
            type TEXT
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS completed_tasks (
            user_id INTEGER, 
            task_id INTEGER,
            PRIMARY KEY (user_id, task_id)
        )""")
        # Только одно задание — подписка
        cur = conn.execute("SELECT COUNT(*) FROM tasks")
        if cur.fetchone()[0] == 0:
            conn.execute(
                "INSERT INTO tasks VALUES (?, ?, ?, ?, ?)",
                (1, "Подписаться на Telegram-канал", 5000, "", "subscribe"),
            )


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def get_or_create_user(user_id: int, username: str):
    with get_db() as conn:
        cur = conn.execute("SELECT id FROM users WHERE id=?", (user_id,))
        if not cur.fetchone():
            conn.execute(
                "INSERT INTO users (id, username, balance) VALUES (?, ?, 0)",
                (user_id, username),
            )
        else:
            conn.execute("UPDATE users SET username=? WHERE id=?", (username, user_id))


def add_balance(user_id: int, amount: int):
    with get_db() as conn:
        conn.execute(
            "UPDATE users SET balance = balance + ? WHERE id=?", (amount, user_id)
        )


def get_user(user_id: int):
    with get_db() as conn:
        cur = conn.execute("SELECT username, balance FROM users WHERE id=?", (user_id,))
        row = cur.fetchone()
        return (
            {"username": row[0], "balance": row[1]}
            if row
            else {"username": "Аноним", "balance": 0}
        )


def get_leaderboard(limit=50):
    with get_db() as conn:
        cur = conn.execute(
            "SELECT id, username, balance FROM users ORDER BY balance DESC LIMIT ?",
            (limit,),
        )
        return [
            {"id": r[0], "username": r[1] or "Аноним", "balance": r[2]}
            for r in cur.fetchall()
        ]


def is_task_completed(user_id: int, task_id: int) -> bool:
    with get_db() as conn:
        cur = conn.execute(
            "SELECT 1 FROM completed_tasks WHERE user_id=? AND task_id=?",
            (user_id, task_id),
        )
        return cur.fetchone() is not None


def mark_task_completed(user_id: int, task_id: int):
    with get_db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO completed_tasks VALUES (?, ?)", (user_id, task_id)
        )


def get_user_tasks_status(user_id: int):
    with get_db() as conn:
        cur = conn.execute("SELECT id, title, reward, type FROM tasks")
        tasks = [
            {"id": r[0], "title": r[1], "reward": r[2], "type": r[3]}
            for r in cur.fetchall()
        ]
    for task in tasks:
        task["done"] = is_task_completed(user_id, task["id"])
    return tasks
