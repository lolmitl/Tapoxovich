import os
from supabase import create_client, Client
from datetime import datetime, timedelta, timezone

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
            'is_banned': False,
            'referrals_count': 0
        }).execute()
    else:
        supabase.table('users').update({
            'username': username,
            'last_active_at': 'now()'
        }).eq('id', user_id).execute()

def get_user(user_id: int):
    """Возвращает все поля пользователя."""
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
    try:
        supabase.table('admin_actions').insert({
            'admin_name': admin_name,
            'action': 'ban',
            'target_user': user.get('username', str(user_id))
        }).execute()
    except:
        pass
    return True

def unban_user(user_id: int, admin_name: str = "admin"):
    user = get_user(user_id)
    if not user:
        return False
    supabase.table('users').update({'is_banned': False}).eq('id', user_id).execute()
    try:
        supabase.table('admin_actions').insert({
            'admin_name': admin_name,
            'action': 'unban',
            'target_user': user.get('username', str(user_id))
        }).execute()
    except:
        pass
    return True

def reset_tournament_balance():
    """Сбрасывает турнирный баланс у всех."""
    supabase.table('users').update({'tournament_balance': 0}).execute()

def reset_user_balance(user_id: int):
    supabase.table('users').update({'balance': 0, 'tournament_balance': 0}).eq('id', user_id).execute()

# ===== ЛИДЕРБОРДЫ =====

def get_leaderboard(limit=50):
    result = supabase.table('users').select('id, username, balance, is_suspicious, is_banned').eq('is_banned', False).order('balance', desc=True).limit(limit).execute()
    return [{"id": r['id'], "username": r['username'] or "Аноним", "balance": r['balance'], "is_suspicious": r['is_suspicious']} for r in result.data]

def get_tournament_leaderboard(limit=50):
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
    reset_tournament_balance()

def stop_tournament():
    supabase.table('tournament_settings').update({'is_active': False}).eq('id', 1).execute()

def is_tournament_active() -> bool:
    settings = get_tournament_settings()
    if not settings.get('is_active'):
        return False
    if settings.get('started_at'):
        try:
            started_str = settings['started_at']
            if started_str.endswith('Z'):
                started_str = started_str[:-1] + '+00:00'
            started = datetime.fromisoformat(started_str)
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            duration = timedelta(hours=settings.get('duration_hours', 72))
            if datetime.now(timezone.utc) - started > duration:
                stop_tournament()
                return False
        except Exception as e:
            print(f"Ошибка проверки времени турнира: {e}")
    return True

# ===== АНТИЧИТ =====

def mark_suspicious(user_id: int):
    """Увеличивает счетчик подозрений."""
    result = supabase.table('users').select('suspicious_count').eq('id', user_id).execute()
    if not result.data:
        return
    new_count = result.data[0]['suspicious_count'] + 1
    supabase.table('users').update({'suspicious_count': new_count}).eq('id', user_id).execute()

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

# ===== РЕФЕРАЛЬНАЯ СИСТЕМА =====

def set_referral(user_id: int, referrer_id: int) -> bool:
    """
    Привязывает пользователя к рефереру.
    Возвращает True, если привязка успешна.
    """
    # Проверяем, не имеет ли уже реферера
    user = get_user(user_id)
    if not user or user.get('referred_by'):
        return False
    
    # Нельзя пригласить самого себя
    if user_id == referrer_id:
        return False
    
    # Проверяем, существует ли реферер
    referrer = get_user(referrer_id)
    if not referrer:
        return False
    
    # Привязываем
    supabase.table('users').update({
        'referred_by': referrer_id
    }).eq('id', user_id).execute()
    
    # Увеличиваем счетчик рефералов у пригласившего
    new_count = referrer.get('referrals_count', 0) + 1
    supabase.table('users').update({
        'referrals_count': new_count
    }).eq('id', referrer_id).execute()
    
    return True

def get_referral_stats(user_id: int) -> dict:
    """Возвращает статистику по рефералам пользователя."""
    user = get_user(user_id)
    if not user:
        return {"count": 0, "earned": 0, "passive_unlocked": False, "referred_by": None}
    
    count = user.get('referrals_count', 0) or 0
    # Заработано на бонусах за приглашения (2500 за каждого)
    earned = count * 2500
    
    return {
        "count": count,
        "earned": earned,
        "passive_unlocked": count >= 5,
        "referred_by": user.get('referred_by')
    }

def add_passive_income(referrer_id: int, amount: int, tournament_active: bool = False):
    """Начисляет пассивный доход рефереру (5% от заработка друга)."""
    if amount <= 0:
        return
    add_balance(referrer_id, amount, tournament_amount=amount if tournament_active else 0)

# ===== АДМИН СТАТИСТИКА =====

def get_admin_stats():
    try:
        all_users = supabase.table('users').select('id, username, balance, tournament_balance, is_suspicious, is_banned, last_active_at, referrals_count').execute()
        users = all_users.data or []
        
        now = datetime.now(timezone.utc)
        active_24h = 0
        suspicious_count = 0
        banned_count = 0
        tournament_leader = None
        
        for u in users:
            if u.get('is_banned'):
                banned_count += 1
            if u.get('is_suspicious'):
                suspicious_count += 1
            if u.get('last_active_at'):
                try:
                    last_active = u['last_active_at']
                    if isinstance(last_active, str):
                        if last_active.endswith('Z'):
                            last_active = last_active[:-1] + '+00:00'
                        last_active = datetime.fromisoformat(last_active)
                    if last_active.tzinfo is None:
                        last_active = last_active.replace(tzinfo=timezone.utc)
                    if (now - last_active).total_seconds() < 24 * 3600:
                        active_24h += 1
                except:
                    pass
        
        # Находим лидера турнира
        tournament_users = [u for u in users if not u.get('is_banned')]
        tournament_users.sort(key=lambda x: x.get('tournament_balance', 0), reverse=True)
        if tournament_users:
            tournament_leader = tournament_users[0]
        
        return {
            'total_users': len(users),
            'active_24h': active_24h,
            'suspicious': suspicious_count,
            'banned': banned_count,
            'tournament_leader': tournament_leader
        }
    except Exception as e:
        print(f"Ошибка get_admin_stats: {e}")
        return {
            'total_users': 0,
            'active_24h': 0,
            'suspicious': 0,
            'banned': 0,
            'tournament_leader': None
        }

def get_all_users(limit=100):
    result = supabase.table('users').select('id, username, balance, tournament_balance, is_suspicious, is_banned, last_active_at, referrals_count, referred_by').order('balance', desc=True).limit(limit).execute()
    return result.data or []
