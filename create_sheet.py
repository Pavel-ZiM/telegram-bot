# -*- coding: utf-8 -*-
"""Создаёт Google Sheets таблицу для бота задач."""
import json, time, jwt, requests, sys, io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

CREDS_PATH = r'C:\Users\New\Projects\Информационка_копия\credentials.json'

# === Auth ===
with open(CREDS_PATH, 'r', encoding='utf-8') as f:
    creds = json.load(f)
now = int(time.time())
tok = jwt.encode({
    'iss': creds['client_email'],
    'scope': 'https://www.googleapis.com/auth/spreadsheets https://www.googleapis.com/auth/drive',
    'aud': creds['token_uri'],
    'iat': now, 'exp': now + 3600
}, creds['private_key'], algorithm='RS256')
r = requests.post(creds['token_uri'], data={
    'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'assertion': tok
}, timeout=30)
token = r.json()['access_token']
headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json; charset=utf-8'}

# === Create spreadsheet ===
body = {
    'properties': {'title': 'Бот задач'},
    'sheets': [
        {'properties': {'title': 'Задачи', 'sheetId': 0}},
        {'properties': {'title': 'Пользователи', 'sheetId': 1}},
        {'properties': {'title': 'Чаты', 'sheetId': 2}},
    ]
}
r = requests.post('https://sheets.googleapis.com/v4/spreadsheets',
    headers=headers, data=json.dumps(body).encode('utf-8'))
sheet_data = r.json()
if 'spreadsheetId' not in sheet_data:
    print(f'Error: {json.dumps(sheet_data, ensure_ascii=False)[:500]}')
    sys.exit(1)
spreadsheet_id = sheet_data['spreadsheetId']
print(f'Spreadsheet ID: {spreadsheet_id}')
print(f'URL: https://docs.google.com/spreadsheets/d/{spreadsheet_id}')

base = f'https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}'

# === Write headers ===
# Задачи
tasks_header = [['ID', 'Задача', 'Ответственный', 'Telegram ID', 'Статус',
                 'Дедлайн', 'Создано', 'Создал', 'Чат', 'Комментарий']]
requests.put(f'{base}/values/Задачи!A1?valueInputOption=USER_ENTERED',
    headers=headers,
    data=json.dumps({'values': tasks_header}, ensure_ascii=False).encode('utf-8'))

# Пользователи
users_header = [['Telegram ID', 'Имя', 'Username', 'Дата подписки']]
requests.put(f'{base}/values/Пользователи!A1?valueInputOption=USER_ENTERED',
    headers=headers,
    data=json.dumps({'values': users_header}, ensure_ascii=False).encode('utf-8'))

# Чаты
chats_header = [['Chat ID', 'Название', 'Дата добавления']]
requests.put(f'{base}/values/Чаты!A1?valueInputOption=USER_ENTERED',
    headers=headers,
    data=json.dumps({'values': chats_header}, ensure_ascii=False).encode('utf-8'))

# === Format ===
title_bg = {'red': 0.11, 'green': 0.11, 'blue': 0.16}
white_text = {'red': 1, 'green': 1, 'blue': 1}

fmt = []
for sid in [0, 1, 2]:
    fmt.append({'repeatCell': {
        'range': {'sheetId': sid, 'startRowIndex': 0, 'endRowIndex': 1, 'startColumnIndex': 0, 'endColumnIndex': 10},
        'cell': {'userEnteredFormat': {
            'backgroundColor': title_bg,
            'textFormat': {'foregroundColor': white_text, 'fontSize': 11, 'bold': True, 'fontFamily': 'Google Sans'},
            'horizontalAlignment': 'CENTER', 'verticalAlignment': 'MIDDLE'
        }},
        'fields': 'userEnteredFormat(backgroundColor,textFormat,horizontalAlignment,verticalAlignment)'
    }})
    fmt.append({'updateSheetProperties': {
        'properties': {'sheetId': sid, 'gridProperties': {'frozenRowCount': 1}},
        'fields': 'gridProperties.frozenRowCount'
    }})

# Column widths for Задачи
task_widths = [50, 300, 130, 100, 100, 100, 130, 130, 150, 250]
for i, w in enumerate(task_widths):
    fmt.append({'updateDimensionProperties': {
        'range': {'sheetId': 0, 'dimension': 'COLUMNS', 'startIndex': i, 'endIndex': i + 1},
        'properties': {'pixelSize': w}, 'fields': 'pixelSize'
    }})

requests.post(f'{base}:batchUpdate', headers=headers,
    data=json.dumps({'requests': fmt}).encode('utf-8'))

# === Share with your Google account ===
drive_url = f'https://www.googleapis.com/drive/v3/files/{spreadsheet_id}/permissions'
requests.post(drive_url, headers=headers,
    data=json.dumps({
        'type': 'anyone',
        'role': 'writer'
    }).encode('utf-8'))

print('Таблица создана и открыта для редактирования!')
print(f'\nДобавь в config.py:\nSPREADSHEET_ID = \'{spreadsheet_id}\'')
