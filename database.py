import os
from supabase import create_client, Client
from datetime import datetime, timedelta

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise Exception("SUPABASE_URL и SUPABASE_KEY не заданы!")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# ===== ПОЛЬЗОВАТЕЛИ =====

def get_or_create_user(user_id: int, username: str):
    result = supabase.table('users').select('id').eq('id', user_id).execute()
    if not result.data:
        supabase.table('users').insert({
            'id': user_id,
            'username': username,
            'balance': 0,
            'tournament_balance': 0,
            'is_suspicious': False,
            'suspicious_count': 0,
            'is_banned': False
        }).execute()
    else:
        supabase.table('users').update({
            'username': username,
            'last_active_at': 'now()'
        }).eq('id', user_id).execute()

def get_user(user_id: int):
    result = supabase.table('users').select('*').eq('id', user_id).execute()
    if result.data:
        return result.data[0]
    return None

def is_user_banned(user_id: int) -> bool:
    user = get_user(user_id)
    return user.get('is_banned', False) if user else False

def add_balance(user_id: int, amount: int, tournament_amount: int = 0):
    """Начисляет основной и/или турнирный баланс."""
    user = get_user(user_id)
    if not user:
        return
    update_data = {'last_active_at': 'now()'}
    if amount > 0:
        update_data['balance'] = user['balance'] + amount
    if tournament_amount > 0:
        update_data['tournament_balance'] = user['tournament_balance'] + tournament_amount
    supabase.table('users').update(update_data).eq('id', user_id).execute()

def ban_user(user_id: int, admin_name: str = "admin"):
    user = get_user(user_id)
    if not user:
        return False
    supabase.table('users').update({'is_banned': True}).eq('id', user_id).execute()
    supabase.table('admin_actions').insert({
        'admin_name': admin_name,
        'action': 'ban',
        'target_user': user.get('username', str(user_id))
    }).execute()
    return True

def unban_user(user_id: int, admin_name: str = "admin"):
    user = get_user(user_id)
    if not user:
        return False
    supabase.table('users').update({'is_banned': False}).eq('id', user_id).execute()
    supabase.table('admin_actions').insert({
        'admin_name': admin_name,
        'action': 'unban',
        'target_user': user.get('username', str(user_id))
    }).execute()
    return True

def reset_tournament_balance():
    """Сбрасывает турнирный баланс у всех."""
    supabase.table('users').update({'tournament_balance': 0}).neq('id', 0).execute()

def reset_user_balance(user_id: int):
    supabase.table('users').update({'balance': 0, 'tournament_balance': 0}).eq('id', user_id).execute()

# ===== ЛИДЕРБОРДЫ =====

def get_leaderboard(limit=50):
    result = supabase.table('users').select('id, username, balance, is_suspicious, is_banned').eq('is_banned', False).order('balance', desc=True).limit(limit).execute()
    return [{"id": r['id'], "username": r['username'] or "Аноним", "balance": r['balance'], "is_suspicious": r['is_suspicious']} for r in result.data]

def get_tournament_leaderboard(limit=50):
    """Топ по турнирному балансу."""
    result = supabase.table('users').select('id, username, tournament_balance, is_suspicious, is_banned').eq('is_banned', False).order('tournament_balance', desc=True).limit(limit).execute()
    return [{"id": r['id'], "username": r['username'] or "Аноним", "balance": r['tournament_balance'], "is_suspicious": r['is_suspicious']} for r in result.data]

# ===== ТУРНИР =====

def get_tournament_settings():
    result = supabase.table('tournament_settings').select('*').eq('id', 1).execute()
    if result.data:
        return result.data[0]
    return {'id': 1, 'is_active': False, 'duration_hours': 72}

def start_tournament(duration_hours: int = 72):
    supabase.table('tournament_settings').update({
        'is_active': True,
        'started_at': 'now()',
        'duration_hours': duration_hours
    }).eq('id', 1).execute()
    # Сбрасываем турнирные счетчики
    reset_tournament_balance()

def stop_tournament():
    supabase.table('tournament_settings').update({'is_active': False}).eq('id', 1).execute()

def is_tournament_active() -> bool:
    settings = get_tournament_settings()
    if not settings.get('is_active'):
        return False
    # Проверяем, не истекло ли время
    if settings.get('started_at'):
        started = datetime.fromisoformat(settings['started_at'].replace('Z', '+00:00'))
        duration = timedelta(hours=settings.get('duration_hours', 72))
        if datetime.now(started.tzinfo) - started > duration:
            stop_tournament()
            return False
    return True

# ===== АНТИЧИТ =====

def mark_suspicious(user_id: int):
    result = supabase.table('users').select('suspicious_count').eq('id', user_id).execute()
    if not result.data:
        return
    new_count = result.data[0]['suspicious_count'] + 1
    update_data = {'suspicious_count': new_count}
    if new_count >= 3:
        update_data['is_suspicious'] = True
    supabase.table('users').update(update_data).eq('id', user_id).execute()

def reset_suspicious(user_id: int):
    supabase.table('users').update({'suspicious_count': 0}).eq('id', user_id).execute()

# ===== ЗАДАНИЯ =====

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

# ===== АДМИН СТАТИСТИКА =====

def get_admin_stats():
    total = supabase.table('users').select('id', count='exact').execute()
    active_24h = supabase.table('users').select('id', count='exact').gte('last_active_at', (datetime.utcnow() - timedelta(hours=24)).isoformat()).execute()
    suspicious = supabase.table('users').select('id', count='exact').eq('is_suspicious', True).execute()
    banned = supabase.table('users').select('id', count='exact').eq('is_banned', True).execute()
    tournament = supabase.table('users').select('id, username, tournament_balance').eq('is_banned', False).order('tournament_balance', desc=True).limit(1).execute()
    
    return {
        'total_users': total.count or 0,
        'active_24h': active_24h.count or 0,
        'suspicious': suspicious.count or 0,
        'banned': banned.count or 0,
        'tournament_leader': tournament.data[0] if tournament.data else None
    }

def get_all_users(limit=100):
    result = supabase.table('users').select('id, username, balance, tournament_balance, is_suspicious, is_banned, last_active_at').order('balance', desc=True).limit(limit).execute()
    return result.data
