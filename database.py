import os
from supabase import create_client, Client

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise Exception("SUPABASE_URL и SUPABASE_KEY не заданы!")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

def get_or_create_user(user_id: int, username: str):
    result = supabase.table('users').select('id').eq('id', user_id).execute()
    if not result.data:
        supabase.table('users').insert({
            'id': user_id,
            'username': username,
            'balance': 0,
            'is_suspicious': False,
            'suspicious_count': 0
        }).execute()
    else:
        supabase.table('users').update({'username': username}).eq('id', user_id).execute()

def add_balance(user_id: int, amount: int):
    result = supabase.table('users').select('balance').eq('id', user_id).execute()
    if result.data:
        new_balance = result.data[0]['balance'] + amount
        supabase.table('users').update({
            'balance': new_balance,
            'last_tap_at': 'now()'
        }).eq('id', user_id).execute()

def get_user(user_id: int):
    result = supabase.table('users').select('username, balance, is_suspicious').eq('id', user_id).execute()
    if result.data:
        return result.data[0]
    return {"username": "Аноним", "balance": 0, "is_suspicious": False}

def get_leaderboard(limit=50):
    result = supabase.table('users').select('id, username, balance, is_suspicious').order('balance', desc=True).limit(limit).execute()
    return [
        {"id": r['id'], "username": r['username'] or "Аноним", "balance": r['balance'], "is_suspicious": r['is_suspicious']}
        for r in result.data
    ]

def mark_suspicious(user_id: int):
    """Увеличивает счётчик подозрений. При 3+ помечает как читера."""
    result = supabase.table('users').select('suspicious_count').eq('id', user_id).execute()
    if not result.data:
        return
    new_count = result.data[0]['suspicious_count'] + 1
    update_data = {'suspicious_count': new_count}
    if new_count >= 3:
        update_data['is_suspicious'] = True
    supabase.table('users').update(update_data).eq('id', user_id).execute()

def reset_suspicious(user_id: int):
    """Сбрасывает счётчик при нормальных кликах (чтобы не копить ложные)."""
    supabase.table('users').update({'suspicious_count': 0}).eq('id', user_id).execute()

def is_task_completed(user_id: int, task_id: int) -> bool:
    result = supabase.table('completed_tasks').select('user_id').eq('user_id', user_id).eq('task_id', task_id).execute()
    return len(result.data) > 0

def mark_task_completed(user_id: int, task_id: int):
    supabase.table('completed_tasks').insert({
        'user_id': user_id,
        'task_id': task_id
    }).execute()

def get_user_tasks_status(user_id: int):
    tasks_result = supabase.table('tasks').select('*').execute()
    tasks = tasks_result.data
    for task in tasks:
        task['done'] = is_task_completed(user_id, task['id'])
    return tasks
