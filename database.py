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
            'tap_power': 1,
            'upgrade_level': 1
        }).execute()
    else:
        supabase.table('users').update({'username': username}).eq('id', user_id).execute()

def add_balance(user_id: int, amount: int):
    result = supabase.table('users').select('balance').eq('id', user_id).execute()
    if result.data:
        current_balance = result.data[0]['balance']
        new_balance = current_balance + amount
        supabase.table('users').update({'balance': new_balance}).eq('id', user_id).execute()

def get_user(user_id: int):
    result = supabase.table('users').select('username, balance, tap_power, upgrade_level').eq('id', user_id).execute()
    if result.data:
        return result.data[0]
    return {"username": "Аноним", "balance": 0, "tap_power": 1, "upgrade_level": 1}

def get_leaderboard(limit=50):
    result = supabase.table('users').select('id, username, balance').order('balance', desc=True).limit(limit).execute()
    return [{"id": r['id'], "username": r['username'] or "Аноним", "balance": r['balance']} for r in result.data]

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

def buy_upgrade(user_id: int, new_level: int, new_power: int, cost: int):
    result = supabase.table('users').select('balance, upgrade_level').eq('id', user_id).execute()
    if not result.data:
        return False
    
    user = result.data[0]
    if user['balance'] < cost:
        return False
    if user['upgrade_level'] >= new_level:
        return False
    
    new_balance = user['balance'] - cost
    supabase.table('users').update({
        'balance': new_balance,
        'tap_power': new_power,
        'upgrade_level': new_level
    }).eq('id', user_id).execute()
    
    return True
