# -*- coding: utf-8 -*-
"""
Telegram-бот для управления задачами команды.
"""
import logging, re, os, sys
from datetime import datetime, timedelta, time as dtime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ConversationHandler, filters, ContextTypes
)
from config import BOT_TOKEN, ADMIN_IDS
import sheets

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

REG_NAME, REG_POSITION = range(2)

P_ICON = {'Высокий': '🔴', 'Средний': '🟡', 'Низкий': '🟢', '': ''}
S_ICON = {'Новая': '⬜', 'В работе': '🔵', 'Готово': '✅'}


# ═══════════════════ Клавиатуры ═══════════════════

def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton('📋 Мои задачи', callback_data='my_tasks'),
         InlineKeyboardButton('➕ Задача', callback_data='new_task')],
        [InlineKeyboardButton('📊 Все задачи', callback_data='all_tasks'),
         InlineKeyboardButton('📈 Моя статистика', callback_data='stats')],
        [InlineKeyboardButton('🔥 На сегодня', callback_data='today'),
         InlineKeyboardButton('📋 Дейлик', callback_data='show_daily')],
    ])


def task_actions(task_id, status, user_id, task):
    btns = []
    row1 = []
    if status == 'Новая':
        row1.append(InlineKeyboardButton('▶ Взять в работу', callback_data=f'st_{task_id}_В работе'))
    if status in ('Новая', 'В работе'):
        row1.append(InlineKeyboardButton('✅ Выполнено', callback_data=f'st_{task_id}_Готово'))
    if row1:
        btns.append(row1)
    btns.append([
        InlineKeyboardButton('💬 Коммент', callback_data=f'cmt_{task_id}'),
    ])
    if _can_manage(user_id, task):
        btns.append([
            InlineKeyboardButton('↗ Передать', callback_data=f'reassign_{task_id}'),
        ])
        btns.append([
            InlineKeyboardButton('✏ Изменить', callback_data=f'edt_{task_id}'),
            InlineKeyboardButton('🗑 Удалить', callback_data=f'del_{task_id}'),
        ])
    btns.append([InlineKeyboardButton('← Назад', callback_data='my_tasks')])
    return InlineKeyboardMarkup(btns)


def _can_manage(user_id, task):
    """Создатель, исполнитель или админ."""
    if user_id in ADMIN_IDS:
        return True
    if str(task.get('telegram_id', '')) == str(user_id):
        return True
    creator = sheets.find_user_by_name(task.get('creator', ''))
    if creator and str(creator['telegram_id']) == str(user_id):
        return True
    return False


def back_btn(target='menu'):
    return InlineKeyboardMarkup([[InlineKeyboardButton('← Назад', callback_data=target)]])


def cancel_btn():
    return InlineKeyboardMarkup([[InlineKeyboardButton('✕ Отмена', callback_data='cancel_input')]])


def _task_line(t):
    s = S_ICON.get(t['status'], '⬜')
    p = P_ICON.get(t['priority'], '')
    dl = f'  · до {t["deadline"]}' if t['deadline'] else ''
    p_str = f' {p}' if p else ''
    overdue = '  🔴' if _is_overdue(t) else ''
    today = '  ⚡' if _is_today(t) else ''
    return f'{s}{p_str}  `#{t["id"]}`  {t["text"]}{dl}{overdue}{today}'


def _divider():
    return '─' * 28


# ═══════════════════ Дедлайн-хелперы ═══════════════════

def _is_overdue(t):
    if not t.get('deadline') or t.get('status') == 'Готово':
        return False
    dl = sheets._parse_deadline(t['deadline'])
    return dl is not None and dl < datetime.now().date()


def _is_today(t):
    if not t.get('deadline') or t.get('status') == 'Готово':
        return False
    dl = sheets._parse_deadline(t['deadline'])
    return dl is not None and dl == datetime.now().date()


# ═══════════════════ /start ═══════════════════

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat

    if chat.type != 'private':
        sheets.add_chat(chat.id, chat.title or 'Чат')
        await update.message.reply_text(
            f'*Бот подключён* ✓\n\n'
            f'{_divider()}\n\n'
            f'`/task`    Имя — задача до ДД.ММ\n'
            f'`/task`    все — задача для всех\n'
            f'`/all`      отметить всех\n'
            f'`/daily`   записать дейлик\n'
            f'`/today`  задачи на сегодня\n'
            f'`/report` отчёт по задачам',
            parse_mode='Markdown'
        )
        return ConversationHandler.END

    existing = sheets.get_user(update.effective_user.id)
    if existing:
        name = existing['name']
        tasks = sheets.get_tasks_for_user(update.effective_user.id)
        task_count = len(tasks)
        overdue = sum(1 for t in tasks if _is_overdue(t))

        greeting = f'*Привет, {name}*\n\n'
        if task_count > 0:
            greeting += f'У тебя *{task_count}* активных задач'
            if overdue > 0:
                greeting += f'  ·  🔴 *{overdue}* просрочено'
            greeting += '\n'
        else:
            greeting += 'Нет активных задач ✓\n'

        await update.message.reply_text(greeting, reply_markup=main_menu(), parse_mode='Markdown')
        return ConversationHandler.END

    welcome = (
        f'*Добро пожаловать!*\n\n'
        f'{_divider()}\n\n'
        f'Для начала работы нужно\n'
        f'пройти короткую регистрацию.\n\n'
        f'Как тебя зовут?'
    )
    await update.message.reply_text(welcome, parse_mode='Markdown')
    return REG_NAME


async def reg_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['reg_name'] = update.message.text.strip()
    await update.message.reply_text('Какая у тебя должность?')
    return REG_POSITION


async def reg_position(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    name = context.user_data['reg_name']
    position = update.message.text.strip()
    sheets.add_user(user.id, name, position, user.username or '')

    await update.message.reply_text(
        f'*Регистрация завершена* ✓\n\n'
        f'{_divider()}\n\n'
        f'👤  {name}\n'
        f'💼  {position}\n\n'
        f'Теперь задачи будут приходить\n'
        f'сюда с кнопками управления.',
        reply_markup=main_menu(),
        parse_mode='Markdown'
    )
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text('Отменено.', reply_markup=main_menu())
    return ConversationHandler.END


# ═══════════════════ Группа: /task, /all ═══════════════════

def _parse_priority(text):
    for marker, level in [('!высокий', 'Высокий'), ('!средний', 'Средний'), ('!низкий', 'Низкий'),
                          ('!в', 'Высокий'), ('!с', 'Средний'), ('!н', 'Низкий')]:
        if marker in text.lower():
            text = re.sub(re.escape(marker), '', text, flags=re.IGNORECASE).strip()
            return text, level
    return text, ''


async def cmd_task_group(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat

    if chat.type == 'private':
        context.user_data['awaiting'] = 'task_text'
        await update.message.reply_text('Напиши текст задачи:', reply_markup=cancel_btn())
        return

    text = update.message.text.replace('/task', '', 1).strip()
    if not text:
        await update.message.reply_text(
            f'*Создание задачи*\n\n'
            f'{_divider()}\n\n'
            f'`/task Имя — описание до ДД.ММ`\n'
            f'`/task все — описание`\n\n'
            f'Приоритет:  `!высокий`  `!средний`  `!низкий`\n\n'
            f'Пример:\n'
            f'`/task Никита — проверить кампании !высокий до 25.03`',
            parse_mode='Markdown'
        )
        return

    deadline = ''
    dl_match = re.search(r'до\s+(\d{1,2}\.\d{2}(?:\.\d{2,4})?)', text)
    if dl_match:
        deadline = dl_match.group(1)
        text = text[:dl_match.start()].strip()

    text, priority = _parse_priority(text)
    creator_user = sheets.get_user(update.effective_user.id)
    creator_name = creator_user['name'] if creator_user else update.effective_user.first_name

    if '—' in text or ' - ' in text:
        sep = '—' if '—' in text else ' - '
        parts = text.split(sep, 1)
        name_part = parts[0].strip().lower()
        task_text = parts[1].strip()
    else:
        name_part = ''
        task_text = text

    sheets.add_chat(chat.id, chat.title or 'Чат')
    pi = P_ICON.get(priority, '')
    dl_line = f'\n📅  До:  {deadline}' if deadline else ''
    pri_line = f'\n{pi}  Приоритет:  {priority}' if priority else ''

    # Для всех
    if name_part in ('все', 'всем', 'all'):
        users = sheets.get_all_users()
        sent = []
        for u in users:
            tid = sheets.add_task(task_text, u['name'], u['telegram_id'], priority, deadline, creator_name, chat.title or 'Чат')
            try:
                await context.bot.send_message(
                    int(u['telegram_id']),
                    f'*Новая задача*  `#{tid}`\n\n'
                    f'{_divider()}\n\n'
                    f'📝  {task_text}\n'
                    f'От:  {creator_name}{pri_line}{dl_line}',
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton('▶ Взять в работу', callback_data=f'st_{tid}_В работе')],
                        [InlineKeyboardButton('📋 Мои задачи', callback_data='my_tasks')]
                    ]),
                    parse_mode='Markdown'
                )
                sent.append(u['name'])
            except Exception as e:
                log.error(f'Не удалось отправить задачу {u["name"]}: {e}')
                sent.append(f'{u["name"]} ✗')

        await update.message.reply_text(
            f'*Задача отправлена всем* ✓\n\n{_divider()}\n\n'
            f'📝  {task_text}\n'
            f'👥  {", ".join(sent)}',
            parse_mode='Markdown'
        )
        return

    user = sheets.find_user_by_name(name_part) if name_part else None
    if name_part and not user:
        await update.message.reply_text(
            f'Пользователь *{name_part}* не найден.\n'
            f'Нужно сначала написать /start боту в личку.',
            parse_mode='Markdown'
        )
        return

    assign_name = user['name'] if user else '—'
    assign_id = user['telegram_id'] if user else None

    tid = sheets.add_task(task_text, assign_name, assign_id, priority, deadline, creator_name, chat.title or 'Чат')

    await update.message.reply_text(
        f'*Задача создана*  `#{tid}`  ✓\n\n'
        f'{_divider()}\n\n'
        f'📝  {task_text}\n'
        f'👤  {assign_name}{pri_line}{dl_line}',
        parse_mode='Markdown'
    )

    if assign_id:
        try:
            await context.bot.send_message(
                int(assign_id),
                f'*Новая задача*  `#{tid}`\n\n'
                f'{_divider()}\n\n'
                f'📝  {task_text}\n'
                f'От:  {creator_name}{pri_line}{dl_line}',
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton('▶ Взять в работу', callback_data=f'st_{tid}_В работе')],
                    [InlineKeyboardButton('📋 Мои задачи', callback_data='my_tasks')]
                ]),
                parse_mode='Markdown'
            )
        except Exception as e:
            log.error(f'Не удалось уведомить {assign_id}: {e}')


async def cmd_all(update: Update, context: ContextTypes.DEFAULT_TYPE):
    users = sheets.get_all_users()
    if not users:
        await update.message.reply_text('Никто ещё не подписался.')
        return
    mentions = []
    for u in users:
        if u.get('username'):
            mentions.append(f'<a href="tg://user?id={u["telegram_id"]}">@{u["username"]}</a>')
        else:
            mentions.append(f'<a href="tg://user?id={u["telegram_id"]}">{u["name"]}</a>')
    await update.message.reply_text(' '.join(mentions), parse_mode='HTML')


# ═══════════════════ /daily ═══════════════════

async def cmd_daily(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.replace('/daily', '', 1).strip()

    if not text:
        dailies = sheets.get_dailies_today()
        if not dailies:
            await update.message.reply_text(
                f'*Дейлики*\n\n{_divider()}\n\n'
                f'Сегодня пока пусто.\n\n'
                f'Напиши  `/daily что сделал`',
                parse_mode='Markdown'
            )
            return
        msg = f'*Дейлики за сегодня*\n\n{_divider()}\n\n'
        for d in dailies:
            msg += f'*{d["name"]}*\n{d["text"]}\n\n'
        await update.message.reply_text(msg, parse_mode='Markdown')
        return

    user = sheets.get_user(update.effective_user.id)
    name = user['name'] if user else update.effective_user.first_name
    sheets.add_daily(name, update.effective_user.id, text)
    await update.message.reply_text(f'Дейлик записан ✓')

    for admin_id in ADMIN_IDS:
        if admin_id != update.effective_user.id:
            try:
                await context.bot.send_message(
                    admin_id,
                    f'*Дейлик от {name}*\n\n{_divider()}\n\n{text}',
                    parse_mode='Markdown'
                )
            except Exception as e:
                log.error(f'Дейлик админу {admin_id}: {e}')


# ═══════════════════ /today ═══════════════════

async def cmd_today(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    tasks = sheets.get_tasks_for_user(uid)
    overdue = [t for t in tasks if _is_overdue(t)]
    today = [t for t in tasks if _is_today(t)]

    if not overdue and not today:
        await update.message.reply_text(
            f'*🔥 На сегодня*\n\n{_divider()}\n\nНет горящих задач ✓',
            reply_markup=main_menu(), parse_mode='Markdown'
        )
        return

    text = f'*🔥 На сегодня*\n\n{_divider()}\n\n'
    if overdue:
        text += f'*Просрочено ({len(overdue)}):*\n'
        for t in overdue:
            text += _task_line(t) + '\n'
        text += '\n'
    if today:
        text += f'*Дедлайн сегодня ({len(today)}):*\n'
        for t in today:
            text += _task_line(t) + '\n'

    await update.message.reply_text(text, reply_markup=main_menu(), parse_mode='Markdown')


# ═══════════════════ /report ═══════════════════

async def cmd_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tasks = sheets.get_all_tasks(include_done=True)
    users = sheets.get_all_users()
    overdue = sheets.get_overdue_tasks()

    active = [t for t in tasks if t['status'] != 'Готово']
    done = [t for t in tasks if t['status'] == 'Готово']

    text = (
        f'*Отчёт по задачам*\n\n'
        f'{_divider()}\n\n'
        f'Всего               {len(tasks)}\n'
        f'✅ Выполнено    {len(done)}\n'
        f'🔵 Активных      {len(active)}\n'
        f'🔴 Просрочено   {len(overdue)}\n'
    )

    if users:
        text += f'\n{_divider()}\n\n'
        for u in users:
            st = sheets.get_user_stats(u['telegram_id'])
            if st['total'] == 0:
                continue
            pct = round(st['done'] / st['total'] * 100) if st['total'] > 0 else 0
            bar = _progress_bar(pct, 8)
            warn = f'  🔴{st["overdue"]}' if st['overdue'] > 0 else ''
            text += f'*{u["name"]}*  {st["done"]}/{st["total"]}  {bar}{warn}\n'

    if overdue:
        text += f'\n{_divider()}\n*Просроченные:*\n\n'
        for t in overdue[:10]:
            text += f'🔴  `#{t["id"]}`  {t["text"]}\n     → {t["assignee"]}  · до {t["deadline"]}\n'

    await update.message.reply_text(text, parse_mode='Markdown')


def _progress_bar(pct, length=10):
    filled = round(pct / 100 * length)
    return '▓' * filled + '░' * (length - filled) + f'  {pct}%'


# ═══════════════════ Кнопки ═══════════════════

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data

    # ── Отмена ввода ──
    if data == 'cancel_input':
        context.user_data['awaiting'] = None
        context.user_data.pop('edit_task_id', None)
        context.user_data.pop('comment_task_id', None)
        await q.edit_message_text('Отменено.', reply_markup=main_menu())
        return

    # ── Меню ──
    if data == 'menu':
        user = sheets.get_user(q.from_user.id)
        name = user['name'] if user else q.from_user.first_name
        tasks = sheets.get_tasks_for_user(q.from_user.id)
        task_count = len(tasks)
        overdue = sum(1 for t in tasks if _is_overdue(t))

        greeting = f'*{name}*\n\n'
        if task_count > 0:
            greeting += f'Активных задач: *{task_count}*'
            if overdue > 0:
                greeting += f'  ·  🔴 *{overdue}*'
            greeting += '\n'
        else:
            greeting += 'Нет активных задач ✓\n'

        await q.edit_message_text(greeting, reply_markup=main_menu(), parse_mode='Markdown')

    elif data == 'my_tasks':
        tasks = sheets.get_tasks_for_user(q.from_user.id)
        if not tasks:
            await q.edit_message_text(
                f'*Мои задачи*\n\n{_divider()}\n\nВсё чисто ✓',
                reply_markup=back_btn(), parse_mode='Markdown'
            )
            return
        text = f'*Мои задачи*\n\n{_divider()}\n\n'
        btns = []
        for t in tasks:
            text += _task_line(t) + '\n'
            btns.append([InlineKeyboardButton(f'#{t["id"]}  {t["text"][:25]}', callback_data=f'tk_{t["id"]}')])
        btns.append([InlineKeyboardButton('← Меню', callback_data='menu')])
        await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(btns), parse_mode='Markdown')

    elif data == 'all_tasks':
        tasks = sheets.get_all_tasks()
        if not tasks:
            await q.edit_message_text(f'*Все задачи*\n\n{_divider()}\n\nНет активных.', reply_markup=back_btn(), parse_mode='Markdown')
            return
        text = f'*Все задачи*\n\n{_divider()}\n\n'
        for t in tasks:
            text += _task_line(t) + f'\n     → {t["assignee"]}\n\n'
        await q.edit_message_text(text, reply_markup=back_btn(), parse_mode='Markdown')

    elif data == 'new_task':
        context.user_data['awaiting'] = 'task_text'
        await q.edit_message_text(
            f'*Новая задача*\n\n{_divider()}\n\nНапиши текст задачи:',
            reply_markup=cancel_btn(), parse_mode='Markdown'
        )

    elif data == 'today':
        uid = q.from_user.id
        tasks = sheets.get_tasks_for_user(uid)
        overdue = [t for t in tasks if _is_overdue(t)]
        today_tasks = [t for t in tasks if _is_today(t)]

        if not overdue and not today_tasks:
            await q.edit_message_text(
                f'*🔥 На сегодня*\n\n{_divider()}\n\nНет горящих задач ✓',
                reply_markup=back_btn(), parse_mode='Markdown'
            )
            return

        text = f'*🔥 На сегодня*\n\n{_divider()}\n\n'
        if overdue:
            text += f'*Просрочено ({len(overdue)}):*\n'
            for t in overdue:
                text += _task_line(t) + '\n'
            text += '\n'
        if today_tasks:
            text += f'*Дедлайн сегодня ({len(today_tasks)}):*\n'
            for t in today_tasks:
                text += _task_line(t) + '\n'
        await q.edit_message_text(text, reply_markup=back_btn(), parse_mode='Markdown')

    elif data == 'stats':
        user = sheets.get_user(q.from_user.id)
        if not user:
            await q.edit_message_text('Не зарегистрирован.', reply_markup=back_btn())
            return
        st = sheets.get_user_stats(q.from_user.id)
        pct = round(st['done'] / st['total'] * 100) if st['total'] > 0 else 0
        bar = _progress_bar(pct)
        text = (
            f'*Статистика  ·  {user["name"]}*\n\n'
            f'{_divider()}\n\n'
            f'Всего задач      {st["total"]}\n'
            f'✅ Выполнено    {st["done"]}\n'
            f'🔵 В работе       {st["in_progress"]}\n'
            f'⬜ Новых           {st["new"]}\n'
            f'🔴 Просрочено   {st["overdue"]}\n\n'
            f'{bar}'
        )
        await q.edit_message_text(text, reply_markup=back_btn(), parse_mode='Markdown')

    elif data == 'show_daily':
        dailies = sheets.get_dailies_today()
        if not dailies:
            text = f'*Дейлики*\n\n{_divider()}\n\nСегодня пусто.'
        else:
            text = f'*Дейлики за сегодня*\n\n{_divider()}\n\n'
            for d in dailies:
                text += f'*{d["name"]}*\n{d["text"]}\n\n'
        btns = [[InlineKeyboardButton('✏ Написать дейлик', callback_data='write_daily')],
                [InlineKeyboardButton('← Меню', callback_data='menu')]]
        await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(btns), parse_mode='Markdown')

    elif data == 'write_daily':
        context.user_data['awaiting'] = 'daily_text'
        await q.edit_message_text('Напиши что сделал за день:', reply_markup=cancel_btn())

    # ── Задача ──
    elif data.startswith('tk_'):
        task_id = data[3:]
        task = sheets.get_task_by_id(task_id)
        if not task:
            await q.edit_message_text('Задача не найдена.', reply_markup=back_btn())
            return
        s = S_ICON.get(task['status'], '⬜')
        p = P_ICON.get(task['priority'], '')
        dl = f'\n📅  До:  {task["deadline"]}' if task['deadline'] else ''
        pri = f'\n{p}  Приоритет:  {task["priority"]}' if task['priority'] else ''
        cmt = f'\n\n💬  {task["comment"]}' if task['comment'] else ''
        overdue_mark = '  🔴 просрочена' if _is_overdue(task) else ''
        today_mark = '  ⚡ сегодня' if _is_today(task) else ''

        text = (
            f'{s}  *Задача*  `#{task["id"]}`{overdue_mark}{today_mark}\n\n'
            f'{_divider()}\n\n'
            f'📝  {task["text"]}\n'
            f'👤  {task["assignee"]}\n'
            f'📊  {task["status"]}{pri}{dl}{cmt}'
        )
        await q.edit_message_text(
            text,
            reply_markup=task_actions(task_id, task['status'], q.from_user.id, task),
            parse_mode='Markdown'
        )

    elif data.startswith('st_'):
        parts = data.split('_', 2)
        task_id, new_status = parts[1], parts[2]
        sheets.update_task_status(task_id, new_status)
        icon = S_ICON.get(new_status, '⬜')
        await q.edit_message_text(
            f'{icon}  Задача  `#{task_id}`  →  *{new_status}*',
            reply_markup=back_btn(), parse_mode='Markdown'
        )

        if new_status == 'Готово':
            task = sheets.get_task_by_id(task_id)
            user = sheets.get_user(q.from_user.id)
            if task and user:
                creator = sheets.find_user_by_name(task['creator'])
                if creator and str(creator['telegram_id']) != str(q.from_user.id):
                    try:
                        await context.bot.send_message(
                            int(creator['telegram_id']),
                            f'✅  *{user["name"]}* выполнил  `#{task_id}`\n\n{task["text"]}',
                            parse_mode='Markdown'
                        )
                    except Exception as e:
                        log.error(f'Уведомление создателю: {e}')

    elif data.startswith('cmt_'):
        task_id = data[4:]
        context.user_data['comment_task_id'] = task_id
        context.user_data['awaiting'] = 'comment'
        await q.edit_message_text(
            f'Комментарий к задаче  `#{task_id}`:',
            reply_markup=cancel_btn(), parse_mode='Markdown'
        )

    elif data.startswith('reassign_'):
        task_id = data[9:]
        task = sheets.get_task_by_id(task_id)
        if task and not _can_manage(q.from_user.id, task):
            await q.edit_message_text('Нет прав.', reply_markup=back_btn())
            return
        users = sheets.get_all_users()
        btns = [[InlineKeyboardButton(u['name'], callback_data=f'reasgn_{task_id}_{u["telegram_id"]}')] for u in users]
        btns.append([InlineKeyboardButton('✕ Отмена', callback_data=f'tk_{task_id}')])
        await q.edit_message_text(f'Передать  `#{task_id}`  кому?', reply_markup=InlineKeyboardMarkup(btns), parse_mode='Markdown')

    elif data.startswith('reasgn_'):
        parts = data.split('_', 2)
        task_id, new_tid = parts[1], parts[2]
        new_user = sheets.get_user(new_tid)
        if new_user:
            sheets.reassign_task(task_id, new_user['name'], new_tid)
            task = sheets.get_task_by_id(task_id)
            await q.edit_message_text(
                f'Задача  `#{task_id}`  →  *{new_user["name"]}*  ✓',
                reply_markup=back_btn(), parse_mode='Markdown'
            )
            try:
                dl_str = f'\n📅  До:  {task["deadline"]}' if task and task['deadline'] else ''
                await context.bot.send_message(
                    int(new_tid),
                    f'*Передана задача*  `#{task_id}`\n\n'
                    f'{_divider()}\n\n'
                    f'📝  {task["text"] if task else ""}{dl_str}',
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton('▶ Взять в работу', callback_data=f'st_{task_id}_В работе')],
                        [InlineKeyboardButton('📋 Мои задачи', callback_data='my_tasks')]
                    ]),
                    parse_mode='Markdown'
                )
            except Exception as e:
                log.error(f'Уведомление при передаче: {e}')

    # ── Удаление задачи ──

    elif data.startswith('del_'):
        task_id = data[4:]
        task = sheets.get_task_by_id(task_id)
        if not task:
            await q.edit_message_text('Задача не найдена.', reply_markup=back_btn())
            return
        if not _can_manage(q.from_user.id, task):
            await q.edit_message_text('Нет прав на удаление.', reply_markup=back_btn(f'tk_{task_id}'))
            return
        btns = [
            [InlineKeyboardButton('🗑 Да, удалить', callback_data=f'dely_{task_id}'),
             InlineKeyboardButton('✕ Отмена', callback_data=f'tk_{task_id}')],
        ]
        await q.edit_message_text(
            f'Удалить задачу  `#{task_id}`?\n\n📝  {task["text"]}',
            reply_markup=InlineKeyboardMarkup(btns), parse_mode='Markdown'
        )

    elif data.startswith('dely_'):
        task_id = data[5:]
        task = sheets.get_task_by_id(task_id)
        if task and not _can_manage(q.from_user.id, task):
            await q.edit_message_text('Нет прав.', reply_markup=back_btn())
            return
        sheets.delete_task(task_id)
        await q.edit_message_text(
            f'Задача  `#{task_id}`  удалена ✓',
            reply_markup=back_btn(), parse_mode='Markdown'
        )

    # ── Редактирование задачи ──

    elif data.startswith('edt_'):
        task_id = data[4:]
        task = sheets.get_task_by_id(task_id)
        if task and not _can_manage(q.from_user.id, task):
            await q.edit_message_text('Нет прав на редактирование.', reply_markup=back_btn(f'tk_{task_id}'))
            return
        btns = [
            [InlineKeyboardButton('📝 Текст', callback_data=f'et_{task_id}'),
             InlineKeyboardButton('📅 Дедлайн', callback_data=f'ed_{task_id}')],
            [InlineKeyboardButton('⚡ Приоритет', callback_data=f'ep_{task_id}')],
            [InlineKeyboardButton('← Назад', callback_data=f'tk_{task_id}')],
        ]
        await q.edit_message_text(
            f'Что изменить в задаче  `#{task_id}`?',
            reply_markup=InlineKeyboardMarkup(btns), parse_mode='Markdown'
        )

    elif data.startswith('et_'):
        task_id = data[3:]
        context.user_data['awaiting'] = 'edit_text'
        context.user_data['edit_task_id'] = task_id
        await q.edit_message_text(
            f'Новый текст для задачи  `#{task_id}`:',
            reply_markup=cancel_btn(), parse_mode='Markdown'
        )

    elif data.startswith('ed_'):
        task_id = data[3:]
        context.user_data['awaiting'] = 'edit_deadline'
        context.user_data['edit_task_id'] = task_id
        await q.edit_message_text(
            f'Новый дедлайн для  `#{task_id}`  (ДД.ММ или «нет»):',
            reply_markup=cancel_btn(), parse_mode='Markdown'
        )

    elif data.startswith('eps_'):
        parts = data.split('_', 2)
        task_id, new_pri = parts[1], parts[2]
        sheets.edit_task_priority(task_id, new_pri)
        pi = P_ICON.get(new_pri, '')
        label = new_pri if new_pri else 'без приоритета'
        await q.edit_message_text(
            f'{pi}  Задача  `#{task_id}`  →  *{label}*',
            reply_markup=back_btn(f'tk_{task_id}'), parse_mode='Markdown'
        )

    elif data.startswith('ep_'):
        task_id = data[3:]
        btns = [
            [InlineKeyboardButton('🔴 Высокий', callback_data=f'eps_{task_id}_Высокий'),
             InlineKeyboardButton('🟡 Средний', callback_data=f'eps_{task_id}_Средний')],
            [InlineKeyboardButton('🟢 Низкий', callback_data=f'eps_{task_id}_Низкий'),
             InlineKeyboardButton('⬜ Без', callback_data=f'eps_{task_id}_')],
        ]
        await q.edit_message_text(
            f'Приоритет для  `#{task_id}`?',
            reply_markup=InlineKeyboardMarkup(btns), parse_mode='Markdown'
        )

    # ── Админ-панель ──

    elif data == 'adm':
        if q.from_user.id not in ADMIN_IDS:
            await q.edit_message_text('Нет доступа.')
            return
        btns = [
            [InlineKeyboardButton('👥 Пользователи', callback_data='adm_users'),
             InlineKeyboardButton('📊 Отчёт', callback_data='adm_report')],
            [InlineKeyboardButton('📢 Рассылка', callback_data='adm_bc'),
             InlineKeyboardButton('📋 Кто не сдал дейлик', callback_data='adm_daily')],
            [InlineKeyboardButton('← Меню', callback_data='menu')],
        ]
        await q.edit_message_text(
            f'*Админ-панель*\n\n{_divider()}',
            reply_markup=InlineKeyboardMarkup(btns), parse_mode='Markdown'
        )

    elif data == 'adm_users':
        if q.from_user.id not in ADMIN_IDS:
            return
        users = sheets.get_all_users()
        if not users:
            await q.edit_message_text('Нет пользователей.', reply_markup=back_btn('adm'))
            return
        text = f'*Пользователи*\n\n{_divider()}\n\n'
        btns = []
        for u in users:
            text += f'👤  *{u["name"]}*  ·  {u["position"]}\n`ID: {u["telegram_id"]}`\n\n'
            btns.append([InlineKeyboardButton(f'🗑 {u["name"]}', callback_data=f'adm_del_{u["telegram_id"]}')])
        btns.append([InlineKeyboardButton('← Назад', callback_data='adm')])
        await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(btns), parse_mode='Markdown')

    elif data.startswith('adm_dely_'):
        if q.from_user.id not in ADMIN_IDS:
            return
        tid = data[9:]
        sheets.delete_user(tid)
        await q.edit_message_text('Пользователь удалён ✓', reply_markup=back_btn('adm_users'))

    elif data.startswith('adm_del_'):
        if q.from_user.id not in ADMIN_IDS:
            return
        tid = data[8:]
        user = sheets.get_user(tid)
        name = user['name'] if user else tid
        btns = [
            [InlineKeyboardButton(f'🗑 Да, удалить', callback_data=f'adm_dely_{tid}'),
             InlineKeyboardButton('✕ Отмена', callback_data='adm_users')],
        ]
        await q.edit_message_text(
            f'Удалить пользователя  *{name}*?',
            reply_markup=InlineKeyboardMarkup(btns), parse_mode='Markdown'
        )

    elif data == 'adm_report':
        if q.from_user.id not in ADMIN_IDS:
            return
        tasks = sheets.get_all_tasks(include_done=True)
        users = sheets.get_all_users()
        overdue = sheets.get_overdue_tasks()
        active = [t for t in tasks if t['status'] != 'Готово']
        done = [t for t in tasks if t['status'] == 'Готово']
        text = (
            f'*Отчёт по задачам*\n\n'
            f'{_divider()}\n\n'
            f'Всего               {len(tasks)}\n'
            f'✅ Выполнено    {len(done)}\n'
            f'🔵 Активных      {len(active)}\n'
            f'🔴 Просрочено   {len(overdue)}\n'
        )
        if users:
            text += f'\n{_divider()}\n\n'
            for u in users:
                st = sheets.get_user_stats(u['telegram_id'])
                if st['total'] == 0:
                    continue
                pct = round(st['done'] / st['total'] * 100) if st['total'] > 0 else 0
                bar = _progress_bar(pct, 8)
                warn = f'  🔴{st["overdue"]}' if st['overdue'] > 0 else ''
                text += f'*{u["name"]}*  {st["done"]}/{st["total"]}  {bar}{warn}\n'
        await q.edit_message_text(text, reply_markup=back_btn('adm'), parse_mode='Markdown')

    elif data == 'adm_bc':
        if q.from_user.id not in ADMIN_IDS:
            return
        context.user_data['awaiting'] = 'broadcast'
        await q.edit_message_text('Напиши сообщение для рассылки всем:', reply_markup=cancel_btn())

    elif data == 'adm_daily':
        if q.from_user.id not in ADMIN_IDS:
            return
        users = sheets.get_all_users()
        dailies = sheets.get_dailies_today()
        submitted_names = {d['name'] for d in dailies}
        missing = [u for u in users if u['name'] not in submitted_names]

        if not missing:
            await q.edit_message_text(
                f'*Дейлики*\n\n{_divider()}\n\nВсе сдали ✓',
                reply_markup=back_btn('adm'), parse_mode='Markdown'
            )
            return

        text = f'*Не сдали дейлик ({len(missing)}/{len(users)}):*\n\n{_divider()}\n\n'
        for u in missing:
            text += f'👤  {u["name"]}\n'
        btns = [
            [InlineKeyboardButton('📢 Напомнить всем', callback_data='adm_ping_daily')],
            [InlineKeyboardButton('← Назад', callback_data='adm')],
        ]
        await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(btns), parse_mode='Markdown')

    elif data == 'adm_ping_daily':
        if q.from_user.id not in ADMIN_IDS:
            return
        users = sheets.get_all_users()
        dailies = sheets.get_dailies_today()
        submitted_names = {d['name'] for d in dailies}
        missing = [u for u in users if u['name'] not in submitted_names]
        sent = 0
        for u in missing:
            try:
                await context.bot.send_message(
                    int(u['telegram_id']),
                    f'⏰  *Напоминание*\n\n{_divider()}\n\nТы ещё не сдал дейлик.\nНапиши  `/daily что сделал`',
                    parse_mode='Markdown'
                )
                sent += 1
            except Exception as e:
                log.error(f'Пинг дейлика {u["name"]}: {e}')
        await q.edit_message_text(
            f'Напоминание отправлено ✓\n{sent}/{len(missing)}',
            reply_markup=back_btn('adm')
        )


# ═══════════════════ Текст в личке ═══════════════════

async def private_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    awaiting = context.user_data.get('awaiting')

    if not awaiting:
        return

    if awaiting == 'task_text':
        context.user_data['task_text'] = update.message.text.strip()
        context.user_data['awaiting'] = 'task_assign'
        users = sheets.get_all_users()
        uid = str(update.effective_user.id)
        btns = [[InlineKeyboardButton('👤 Себе', callback_data=f'asgn_{uid}')]]
        for u in users:
            if str(u['telegram_id']) != uid:
                btns.append([InlineKeyboardButton(f'{u["name"]}', callback_data=f'asgn_{u["telegram_id"]}')])
        btns.append([InlineKeyboardButton('⏭ Без ответственного', callback_data='asgn_none')])
        await update.message.reply_text('Кому назначить?', reply_markup=InlineKeyboardMarkup(btns))

    elif awaiting == 'task_deadline':
        dl = update.message.text.strip()
        if dl.lower() in ('нет', '-', ''):
            dl = ''
        await _create_task_private(update, context, dl)

    elif awaiting == 'comment':
        task_id = context.user_data.get('comment_task_id')
        user = sheets.get_user(update.effective_user.id)
        name = user['name'] if user else update.effective_user.first_name
        sheets.add_task_comment(task_id, f'{name}: {update.message.text.strip()}')
        context.user_data['awaiting'] = None
        await update.message.reply_text(f'Комментарий добавлен ✓', reply_markup=main_menu())

    elif awaiting == 'daily_text':
        user = sheets.get_user(update.effective_user.id)
        name = user['name'] if user else update.effective_user.first_name
        sheets.add_daily(name, update.effective_user.id, update.message.text.strip())
        context.user_data['awaiting'] = None
        await update.message.reply_text('Дейлик записан ✓', reply_markup=main_menu())
        for admin_id in ADMIN_IDS:
            if admin_id != update.effective_user.id:
                try:
                    await context.bot.send_message(
                        admin_id,
                        f'*Дейлик от {name}*\n\n{_divider()}\n\n{update.message.text.strip()}',
                        parse_mode='Markdown'
                    )
                except Exception as e:
                    log.error(f'Дейлик админу: {e}')

    elif awaiting == 'edit_text':
        task_id = context.user_data.get('edit_task_id')
        sheets.edit_task_text(task_id, update.message.text.strip())
        context.user_data['awaiting'] = None
        await update.message.reply_text(
            f'Текст задачи  `#{task_id}`  обновлён ✓',
            reply_markup=main_menu(), parse_mode='Markdown'
        )

    elif awaiting == 'edit_deadline':
        task_id = context.user_data.get('edit_task_id')
        dl = update.message.text.strip()
        if dl.lower() in ('нет', '-', '0'):
            dl = ''
        sheets.edit_task_deadline(task_id, dl)
        context.user_data['awaiting'] = None
        label = dl if dl else 'без дедлайна'
        await update.message.reply_text(
            f'Дедлайн задачи  `#{task_id}`  →  *{label}*  ✓',
            reply_markup=main_menu(), parse_mode='Markdown'
        )

    elif awaiting == 'broadcast':
        if update.effective_user.id not in ADMIN_IDS:
            context.user_data['awaiting'] = None
            return
        users = sheets.get_all_users()
        text = update.message.text.strip()
        sent = 0
        for u in users:
            try:
                await context.bot.send_message(
                    int(u['telegram_id']),
                    f'*Объявление*\n\n{_divider()}\n\n{text}',
                    parse_mode='Markdown'
                )
                sent += 1
            except Exception as e:
                log.error(f'Рассылка {u["name"]}: {e}')
        context.user_data['awaiting'] = None
        await update.message.reply_text(
            f'Рассылка отправлена ✓\nПолучили:  {sent}/{len(users)}',
            reply_markup=main_menu()
        )


async def _create_task_private(update, context, deadline):
    task_text = context.user_data['task_text']
    assign_name = context.user_data.get('assign_name', '—')
    assign_id = context.user_data.get('assign_id')
    priority = context.user_data.get('task_priority', '')
    creator = sheets.get_user(update.effective_user.id)
    creator_name = creator['name'] if creator else update.effective_user.first_name

    tid = sheets.add_task(task_text, assign_name, assign_id, priority, deadline, creator_name, 'ЛС')
    context.user_data['awaiting'] = None

    pi = P_ICON.get(priority, '')
    dl_str = f'\n📅  До:  {deadline}' if deadline else ''
    pri_str = f'\n{pi}  {priority}' if priority else ''

    await update.message.reply_text(
        f'*Задача создана*  `#{tid}`  ✓\n\n'
        f'{_divider()}\n\n'
        f'📝  {task_text}\n'
        f'👤  {assign_name}{pri_str}{dl_str}',
        reply_markup=main_menu(), parse_mode='Markdown'
    )

    if assign_id and str(assign_id) != str(update.effective_user.id):
        try:
            await context.bot.send_message(
                int(assign_id),
                f'*Новая задача*  `#{tid}`\n\n'
                f'{_divider()}\n\n'
                f'📝  {task_text}\n'
                f'От:  {creator_name}{pri_str}{dl_str}',
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton('▶ Взять в работу', callback_data=f'st_{tid}_В работе')],
                    [InlineKeyboardButton('📋 Мои задачи', callback_data='my_tasks')]
                ]),
                parse_mode='Markdown'
            )
        except Exception as e:
            log.error(f'Уведомление при создании: {e}')


async def assign_pick(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.data == 'asgn_none':
        context.user_data['assign_id'] = None
        context.user_data['assign_name'] = '—'
    else:
        uid = q.data.split('_')[1]
        user = sheets.get_user(uid)
        context.user_data['assign_id'] = uid
        context.user_data['assign_name'] = user['name'] if user else '—'

    btns = [
        [InlineKeyboardButton('🔴 Высокий', callback_data='pri_Высокий'),
         InlineKeyboardButton('🟡 Средний', callback_data='pri_Средний')],
        [InlineKeyboardButton('🟢 Низкий', callback_data='pri_Низкий'),
         InlineKeyboardButton('⏭ Без', callback_data='pri_none')],
    ]
    await q.edit_message_text('Приоритет:', reply_markup=InlineKeyboardMarkup(btns))


async def priority_pick(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    pri = q.data[4:]
    context.user_data['task_priority'] = '' if pri == 'none' else pri
    context.user_data['awaiting'] = 'task_deadline'
    await q.edit_message_text('Дедлайн?  (25.03  или  «нет»):', reply_markup=cancel_btn())


# ═══════════════════ Напоминания ═══════════════════

async def daily_reminders(context: ContextTypes.DEFAULT_TYPE):
    # Просроченные
    overdue = sheets.get_overdue_tasks()
    for t in overdue:
        if t['telegram_id']:
            try:
                await context.bot.send_message(
                    int(t['telegram_id']),
                    f'🔴  *Просрочена*  `#{t["id"]}`\n\n'
                    f'{t["text"]}\n'
                    f'Дедлайн:  {t["deadline"]}',
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton('✅ Выполнено', callback_data=f'st_{t["id"]}_Готово')],
                    ]),
                    parse_mode='Markdown'
                )
            except Exception as e:
                log.error(f'Напоминание просрочка #{t["id"]}: {e}')

    # Дедлайн завтра
    upcoming = sheets.get_upcoming_tasks(days=1)
    for t in upcoming:
        if t['telegram_id']:
            try:
                await context.bot.send_message(
                    int(t['telegram_id']),
                    f'⏰  *Завтра дедлайн*  `#{t["id"]}`\n\n{t["text"]}',
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton('✅ Выполнено', callback_data=f'st_{t["id"]}_Готово')],
                    ]),
                    parse_mode='Markdown'
                )
            except Exception as e:
                log.error(f'Напоминание завтра #{t["id"]}: {e}')

    # Дедлайн сегодня
    today_tasks = sheets.get_today_tasks()
    for t in today_tasks:
        if t['telegram_id']:
            try:
                await context.bot.send_message(
                    int(t['telegram_id']),
                    f'⚡  *Сегодня дедлайн*  `#{t["id"]}`\n\n{t["text"]}',
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton('✅ Выполнено', callback_data=f'st_{t["id"]}_Готово')],
                    ]),
                    parse_mode='Markdown'
                )
            except Exception as e:
                log.error(f'Напоминание сегодня #{t["id"]}: {e}')

    # Сводка админу
    if overdue and ADMIN_IDS:
        text = f'🔴  *Просрочено:  {len(overdue)}*\n\n{_divider()}\n\n'
        for t in overdue:
            text += f'`#{t["id"]}`  {t["text"]}  →  {t["assignee"]}\n'
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(admin_id, text, parse_mode='Markdown')
            except Exception as e:
                log.error(f'Сводка админу {admin_id}: {e}')


async def daily_check(context: ContextTypes.DEFAULT_TYPE):
    """19:00 — кто не сдал дейлик."""
    users = sheets.get_all_users()
    dailies = sheets.get_dailies_today()
    submitted_names = {d['name'] for d in dailies}
    missing = [u for u in users if u['name'] not in submitted_names]

    if not missing:
        return

    # Отчёт админу
    text = f'📋  *Не сдали дейлик ({len(missing)}/{len(users)}):*\n\n{_divider()}\n\n'
    for u in missing:
        text += f'👤  {u["name"]}\n'
    for admin_id in ADMIN_IDS:
        try:
            await context.bot.send_message(admin_id, text, parse_mode='Markdown')
        except Exception as e:
            log.error(f'Отчёт дейликов админу {admin_id}: {e}')

    # Пинг тем, кто не сдал
    for u in missing:
        try:
            await context.bot.send_message(
                int(u['telegram_id']),
                f'⏰  Ты ещё не сдал дейлик.\nНапиши  `/daily что сделал`',
                parse_mode='Markdown'
            )
        except Exception as e:
            log.error(f'Пинг дейлика {u["name"]}: {e}')


# ═══════════════════ Бот в чат ═══════════════════

async def new_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    for m in update.message.new_chat_members:
        if m.id == context.bot.id:
            sheets.add_chat(update.effective_chat.id, update.effective_chat.title or 'Чат')
            await update.message.reply_text(
                f'*Бот подключён* ✓\n\n'
                f'{_divider()}\n\n'
                f'`/task`     Имя — задача до ДД.ММ\n'
                f'`/all`       отметить всех\n'
                f'`/daily`    дейлик\n'
                f'`/today`   на сегодня\n'
                f'`/report`  отчёт',
                parse_mode='Markdown'
            )


async def cmd_myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f'`{update.effective_user.id}`', parse_mode='Markdown')


async def track_group_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Автодетект: запоминаем всех, кто пишет в группе, без регистрации."""
    if not update.message or not update.effective_user:
        return
    user = update.effective_user
    if user.is_bot:
        return
    existing = sheets.get_user(user.id)
    if not existing:
        name = user.first_name or 'Без имени'
        sheets.add_user(user.id, name, 'Участник', user.username or '')


# ═══════════════════ /restart ═══════════════════

async def cmd_restart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text('Нет доступа.')
        return
    await update.message.reply_text('Перезапускаюсь...')
    import subprocess
    subprocess.Popen([sys.executable] + sys.argv, cwd=os.getcwd())
    os._exit(0)


# ═══════════════════ /admin ═══════════════════

async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text('Нет доступа.')
        return
    btns = [
        [InlineKeyboardButton('👥 Пользователи', callback_data='adm_users'),
         InlineKeyboardButton('📊 Отчёт', callback_data='adm_report')],
        [InlineKeyboardButton('📢 Рассылка', callback_data='adm_bc'),
         InlineKeyboardButton('📋 Кто не сдал дейлик', callback_data='adm_daily')],
        [InlineKeyboardButton('← Меню', callback_data='menu')],
    ]
    await update.message.reply_text(
        f'*Админ-панель*\n\n{_divider()}',
        reply_markup=InlineKeyboardMarkup(btns), parse_mode='Markdown'
    )


# ═══════════════════ Запуск ═══════════════════

def main():
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(ConversationHandler(
        entry_points=[CommandHandler('start', start)],
        states={
            REG_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, reg_name)],
            REG_POSITION: [MessageHandler(filters.TEXT & ~filters.COMMAND, reg_position)],
        },
        fallbacks=[CommandHandler('cancel', cancel)],
    ))

    app.add_handler(CommandHandler('task', cmd_task_group))
    app.add_handler(CommandHandler('all', cmd_all))
    app.add_handler(CommandHandler('daily', cmd_daily))
    app.add_handler(CommandHandler('today', cmd_today))
    app.add_handler(CommandHandler('report', cmd_report))
    app.add_handler(CommandHandler('admin', cmd_admin))
    app.add_handler(CommandHandler('restart', cmd_restart))
    app.add_handler(CommandHandler('myid', cmd_myid))

    app.add_handler(CallbackQueryHandler(assign_pick, pattern=r'^asgn_'))
    app.add_handler(CallbackQueryHandler(priority_pick, pattern=r'^pri_'))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, private_text))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, new_member))
    app.add_handler(MessageHandler(filters.TEXT & filters.ChatType.GROUPS, track_group_member))

    app.job_queue.run_daily(daily_reminders, time=dtime(hour=4, minute=0))   # 09:00 UTC+5
    app.job_queue.run_daily(daily_check, time=dtime(hour=14, minute=0))      # 19:00 UTC+5

    async def on_startup(app):
        await app.bot.set_my_commands([
            ('start', 'Запустить бота'),
            ('task', 'Создать задачу'),
            ('all', 'Отметить всех'),
            ('daily', 'Дейлик'),
            ('today', 'Задачи на сегодня'),
            ('report', 'Отчёт по задачам'),
            ('admin', 'Админ-панель'),
            ('restart', 'Перезапуск бота'),
        ])
        for chat in sheets.get_all_chats():
            try:
                await app.bot.send_message(int(chat['chat_id']), '✅  Бот перезапущен и готов к работе.')
            except Exception:
                pass

    app.post_init = on_startup
    print('Бот запущен!')
    app.run_polling(drop_pending_updates=True)


if __name__ == '__main__':
    main()
