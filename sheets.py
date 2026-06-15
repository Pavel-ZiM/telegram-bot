# -*- coding: utf-8 -*-
"""Работа с Google Sheets — задачи, пользователи, дейлики."""
import json, time, logging, jwt, requests
from datetime import datetime, timedelta
from config import CREDS_PATH, SPREADSHEET_ID

log = logging.getLogger(__name__)


# ==================== API ====================

def _get_token():
    with open(CREDS_PATH, 'r', encoding='utf-8') as f:
        creds = json.load(f)
    now = int(time.time())
    tok = jwt.encode({
        'iss': creds['client_email'],
        'scope': 'https://www.googleapis.com/auth/spreadsheets',
        'aud': creds['token_uri'],
        'iat': now, 'exp': now + 3600
    }, creds['private_key'], algorithm='RS256')
    r = requests.post(creds['token_uri'], data={
        'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'assertion': tok
    }, timeout=30)
    data = r.json()
    if 'access_token' not in data:
        log.error(f'Ошибка получения токена: {data}')
        raise RuntimeError('Google auth failed')
    return data['access_token']


_token = None
_token_time = 0


def _headers():
    global _token, _token_time
    now = time.time()
    if _token is None or now - _token_time > 3000:
        _token = _get_token()
        _token_time = now
    return {'Authorization': f'Bearer {_token}', 'Content-Type': 'application/json; charset=utf-8'}


def _base():
    return f'https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID}'


# ==================== Кэш ====================

_cache = {}
_cache_time = {}
CACHE_TTL = 15


def _read_sheet(sheet_name):
    now = time.time()
    if sheet_name in _cache and now - _cache_time.get(sheet_name, 0) < CACHE_TTL:
        return _cache[sheet_name]
    for attempt in range(3):
        try:
            r = requests.get(f'{_base()}/values/{sheet_name}!A:Z', headers=_headers(), timeout=30)
            if r.status_code == 429:
                log.warning(f'Rate limit на чтение {sheet_name}, попытка {attempt + 1}')
                time.sleep(2 ** attempt)
                continue
            if r.status_code != 200:
                log.error(f'Ошибка чтения {sheet_name}: {r.status_code} {r.text[:200]}')
                return _cache.get(sheet_name, [])
            data = r.json().get('values', [])
            _cache[sheet_name] = data
            _cache_time[sheet_name] = now
            return data
        except requests.RequestException as e:
            log.error(f'Сетевая ошибка чтения {sheet_name}: {e}')
            if attempt == 2:
                return _cache.get(sheet_name, [])
            time.sleep(2 ** attempt)
    return _cache.get(sheet_name, [])


def _invalidate(sheet_name):
    _cache.pop(sheet_name, None)
    _cache_time.pop(sheet_name, None)


def _append_row(sheet_name, row):
    for attempt in range(3):
        try:
            r = requests.post(
                f'{_base()}/values/{sheet_name}!A:A:append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS',
                headers=_headers(),
                data=json.dumps({'values': [row]}, ensure_ascii=False).encode('utf-8'),
                timeout=30
            )
            if r.status_code == 429:
                time.sleep(2 ** attempt)
                continue
            if r.status_code not in (200, 201):
                log.error(f'Ошибка записи в {sheet_name}: {r.status_code} {r.text[:200]}')
            _invalidate(sheet_name)
            return
        except requests.RequestException as e:
            log.error(f'Сетевая ошибка записи {sheet_name}: {e}')
            if attempt == 2:
                return
            time.sleep(2 ** attempt)


def _update_cell(sheet_name, cell, value):
    for attempt in range(3):
        try:
            r = requests.put(
                f'{_base()}/values/{sheet_name}!{cell}?valueInputOption=USER_ENTERED',
                headers=_headers(),
                data=json.dumps({'values': [[value]]}, ensure_ascii=False).encode('utf-8'),
                timeout=30
            )
            if r.status_code == 429:
                time.sleep(2 ** attempt)
                continue
            if r.status_code != 200:
                log.error(f'Ошибка обновления {sheet_name}!{cell}: {r.status_code}')
            _invalidate(sheet_name)
            return
        except requests.RequestException as e:
            log.error(f'Сетевая ошибка обновления {sheet_name}!{cell}: {e}')
            if attempt == 2:
                return
            time.sleep(2 ** attempt)


# Колонки задач: A=ID, B=Задача, C=Ответственный, D=TelegramID, E=Статус,
#                F=Приоритет, G=Дедлайн, H=Создано, I=Создал, J=Чат, K=Комментарий

def _row(r, i, default=''):
    return r[i] if len(r) > i else default


def _parse_task(row, row_num):
    return {
        'id': _row(row, 0),
        'text': _row(row, 1),
        'assignee': _row(row, 2),
        'telegram_id': _row(row, 3),
        'status': _row(row, 4),
        'priority': _row(row, 5),
        'deadline': _row(row, 6),
        'created': _row(row, 7),
        'creator': _row(row, 8),
        'chat': _row(row, 9),
        'comment': _row(row, 10),
        'row': row_num,
    }


PRIORITY_ORDER = {'Высокий': 0, 'Средний': 1, 'Низкий': 2, '': 3}


def _parse_deadline(dl_str):
    """Парсит дедлайн, возвращает date или None. Учитывает переход года."""
    try:
        parts = dl_str.split('.')
        now = datetime.now()
        if len(parts) == 2:
            dl_date = datetime.strptime(f'{dl_str}.{now.year}', '%d.%m.%Y')
            if (now - dl_date).days > 180:
                dl_date = datetime.strptime(f'{dl_str}.{now.year + 1}', '%d.%m.%Y')
        else:
            dl_date = datetime.strptime(dl_str, '%d.%m.%Y')
        return dl_date.date()
    except (ValueError, TypeError):
        return None


# ==================== Пользователи ====================

def get_user(telegram_id):
    rows = _read_sheet('Пользователи')
    for row in rows[1:]:
        if row and str(row[0]) == str(telegram_id):
            return {
                'telegram_id': row[0],
                'name': _row(row, 1),
                'position': _row(row, 2),
                'username': _row(row, 3),
            }
    return None


def add_user(telegram_id, name, position, username):
    date = time.strftime('%d.%m.%Y %H:%M')
    _append_row('Пользователи', [str(telegram_id), name, position, username, date])


def get_all_users():
    rows = _read_sheet('Пользователи')
    users = []
    for row in rows[1:]:
        if row and row[0] and row[0] != '[удалён]':
            users.append({
                'telegram_id': row[0],
                'name': _row(row, 1),
                'position': _row(row, 2),
                'username': _row(row, 3),
            })
    return users


def find_user_by_name(name):
    if not name:
        return None
    name_lower = name.lower().strip()
    users = get_all_users()
    for u in users:
        if u['name'].lower() == name_lower:
            return u
    for u in users:
        if name_lower in u['name'].lower():
            return u
    return None


def delete_user(telegram_id):
    rows = _read_sheet('Пользователи')
    for i, row in enumerate(rows[1:], start=2):
        if row and str(row[0]) == str(telegram_id):
            _update_cell('Пользователи', f'A{i}', '[удалён]')
            _update_cell('Пользователи', f'B{i}', '[удалён]')
            return True
    return False


# ==================== Чаты ====================

def get_chat(chat_id):
    rows = _read_sheet('Чаты')
    for row in rows[1:]:
        if row and str(row[0]) == str(chat_id):
            return True
    return False


def get_all_chats():
    rows = _read_sheet('Чаты')
    chats = []
    for row in rows[1:]:
        if row and row[0]:
            chats.append({'chat_id': row[0], 'title': _row(row, 1)})
    return chats


def add_chat(chat_id, title):
    if not get_chat(chat_id):
        _append_row('Чаты', [str(chat_id), title, time.strftime('%d.%m.%Y %H:%M')])


# ==================== Задачи ====================

def _next_task_id():
    rows = _read_sheet('Задачи')
    max_id = 0
    for row in rows[1:]:
        if row:
            try:
                max_id = max(max_id, int(row[0]))
            except (ValueError, IndexError):
                pass
    return max_id + 1


def add_task(text, assignee_name, assignee_tid, priority, deadline, creator_name, chat_name):
    task_id = _next_task_id()
    created = time.strftime('%d.%m.%Y %H:%M')
    _append_row('Задачи', [
        str(task_id), text, assignee_name, str(assignee_tid) if assignee_tid else '',
        'Новая', priority or '', deadline or '', created, creator_name, chat_name, ''
    ])
    return task_id


def get_tasks_for_user(telegram_id):
    rows = _read_sheet('Задачи')
    tasks = []
    for i, row in enumerate(rows[1:], start=2):
        if row and str(_row(row, 3)) == str(telegram_id) and _row(row, 4) not in ('Готово', 'Удалена'):
            tasks.append(_parse_task(row, i))
    tasks.sort(key=lambda t: PRIORITY_ORDER.get(t['priority'], 3))
    return tasks


def get_all_tasks(include_done=False):
    rows = _read_sheet('Задачи')
    tasks = []
    for i, row in enumerate(rows[1:], start=2):
        if not row:
            continue
        status = _row(row, 4)
        if status == 'Удалена':
            continue
        if not include_done and status == 'Готово':
            continue
        tasks.append(_parse_task(row, i))
    tasks.sort(key=lambda t: PRIORITY_ORDER.get(t['priority'], 3))
    return tasks


def update_task_status(task_id, new_status):
    rows = _read_sheet('Задачи')
    for i, row in enumerate(rows[1:], start=2):
        if row and str(row[0]) == str(task_id):
            _update_cell('Задачи', f'E{i}', new_status)
            return True
    return False


def reassign_task(task_id, new_name, new_tid):
    rows = _read_sheet('Задачи')
    for i, row in enumerate(rows[1:], start=2):
        if row and str(row[0]) == str(task_id):
            _update_cell('Задачи', f'C{i}', new_name)
            _update_cell('Задачи', f'D{i}', str(new_tid))
            return True
    return False


def add_task_comment(task_id, comment):
    rows = _read_sheet('Задачи')
    for i, row in enumerate(rows[1:], start=2):
        if row and str(row[0]) == str(task_id):
            existing = _row(row, 10)
            new = f'{existing}\n{comment}'.strip() if existing else comment
            _update_cell('Задачи', f'K{i}', new)
            return True
    return False


def get_task_by_id(task_id):
    rows = _read_sheet('Задачи')
    for i, row in enumerate(rows[1:], start=2):
        if row and str(row[0]) == str(task_id):
            return _parse_task(row, i)
    return None


def delete_task(task_id):
    rows = _read_sheet('Задачи')
    for i, row in enumerate(rows[1:], start=2):
        if row and str(row[0]) == str(task_id):
            _update_cell('Задачи', f'E{i}', 'Удалена')
            return True
    return False


def edit_task_text(task_id, new_text):
    rows = _read_sheet('Задачи')
    for i, row in enumerate(rows[1:], start=2):
        if row and str(row[0]) == str(task_id):
            _update_cell('Задачи', f'B{i}', new_text)
            return True
    return False


def edit_task_deadline(task_id, new_deadline):
    rows = _read_sheet('Задачи')
    for i, row in enumerate(rows[1:], start=2):
        if row and str(row[0]) == str(task_id):
            _update_cell('Задачи', f'G{i}', new_deadline)
            return True
    return False


def edit_task_priority(task_id, new_priority):
    rows = _read_sheet('Задачи')
    for i, row in enumerate(rows[1:], start=2):
        if row and str(row[0]) == str(task_id):
            _update_cell('Задачи', f'F{i}', new_priority)
            return True
    return False


def get_overdue_tasks():
    now = datetime.now().date()
    tasks = get_all_tasks()
    overdue = []
    for t in tasks:
        if not t['deadline']:
            continue
        dl = _parse_deadline(t['deadline'])
        if dl and dl < now:
            overdue.append(t)
    return overdue


def get_upcoming_tasks(days=1):
    target = (datetime.now() + timedelta(days=days)).date()
    tasks = get_all_tasks()
    upcoming = []
    for t in tasks:
        if not t['deadline']:
            continue
        dl = _parse_deadline(t['deadline'])
        if dl and dl == target:
            upcoming.append(t)
    return upcoming


def get_today_tasks():
    today = datetime.now().date()
    tasks = get_all_tasks()
    return [t for t in tasks if t['deadline'] and _parse_deadline(t['deadline']) == today]


def get_user_stats(telegram_id):
    rows = _read_sheet('Задачи')
    total = done = overdue = in_progress = 0
    now = datetime.now().date()

    for row in rows[1:]:
        if not row or str(_row(row, 3)) != str(telegram_id) or _row(row, 4) == 'Удалена':
            continue
        total += 1
        status = _row(row, 4)
        if status == 'Готово':
            done += 1
        elif status == 'В работе':
            in_progress += 1

        if status != 'Готово':
            dl = _row(row, 6)
            if dl:
                dl_date = _parse_deadline(dl)
                if dl_date and dl_date < now:
                    overdue += 1

    return {
        'total': total,
        'done': done,
        'in_progress': in_progress,
        'new': total - done - in_progress,
        'overdue': overdue,
    }


# ==================== Дейлики ====================

def add_daily(author_name, author_tid, text):
    date = time.strftime('%d.%m.%Y %H:%M')
    _append_row('Дейлики', [date, author_name, str(author_tid), text])


def get_dailies_today():
    rows = _read_sheet('Дейлики')
    today = time.strftime('%d.%m.%Y')
    dailies = []
    for row in rows[1:]:
        if not row:
            continue
        if _row(row, 0).startswith(today):
            dailies.append({
                'date': row[0],
                'name': _row(row, 1),
                'text': _row(row, 3),
            })
    return dailies
