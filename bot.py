import asyncio
import logging
from dataclasses import dataclass

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup

from config import load_settings
from database import (
    add_account,
    add_preset,
    create_stat,
    delete_account,
    delete_preset,
    finish_stat,
    get_account,
    get_last_stats,
    get_preset,
    get_setting,
    get_subscribers,
    init_db,
    list_accounts,
    list_presets,
    set_account_active,
    set_setting,
    upsert_subscriber,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("broadcast.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)

error_logger = logging.getLogger("errors")
error_handler = logging.FileHandler("errors.log", encoding="utf-8")
error_logger.addHandler(error_handler)


class PresetCreate(StatesGroup):
    waiting_name = State()
    waiting_text = State()
    waiting_delay = State()
    waiting_limit = State()


class AccountCreate(StatesGroup):
    waiting_title = State()
    waiting_api_id = State()
    waiting_api_hash = State()
    waiting_phone = State()


class SettingsEdit(StatesGroup):
    waiting_delay = State()
    waiting_limit = State()


@dataclass
class BroadcastStatus:
    running: bool = False
    sent: int = 0
    errors: int = 0
    total: int = 0
    stop_requested: bool = False


status = BroadcastStatus()


main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="➕ Добавить аккаунт"), KeyboardButton(text="👤 Управление аккаунтами")],
        [KeyboardButton(text="📦 Пресеты рассылок"), KeyboardButton(text="🚀 Запустить рассылку")],
        [KeyboardButton(text="📊 Статус рассылок"), KeyboardButton(text="📈 Статистика")],
        [KeyboardButton(text="⚙️ Настройки"), KeyboardButton(text="🧠 Инструменты")],
        [KeyboardButton(text="⏹ Остановить рассылку")],
    ],
    resize_keyboard=True,
)

presets_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="➕ Создать пресет"), KeyboardButton(text="📋 Список пресетов")],
        [KeyboardButton(text="🗑 Удалить пресет")],
        [KeyboardButton(text="⬅️ Назад")],
    ],
    resize_keyboard=True,
)

accounts_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="➕ Добавить аккаунт"), KeyboardButton(text="📋 Список аккаунтов")],
        [KeyboardButton(text="🔄 Переподключить аккаунт"), KeyboardButton(text="📊 Статус аккаунта")],
        [KeyboardButton(text="❌ Удалить аккаунт")],
        [KeyboardButton(text="⬅️ Назад")],
    ],
    resize_keyboard=True,
)

settings_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="⏱ Установить задержку по умолчанию")],
        [KeyboardButton(text="🔢 Установить лимит по умолчанию")],
        [KeyboardButton(text="📄 Показать настройки")],
        [KeyboardButton(text="⬅️ Назад")],
    ],
    resize_keyboard=True,
)

tools_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🔎 Проверка чата"), KeyboardButton(text="📂 Парсер папок")],
        [KeyboardButton(text="🧰 Автопарсер чатов")],
        [KeyboardButton(text="⬅️ Назад")],
    ],
    resize_keyboard=True,
)


async def is_admin(message: Message, admin_ids: set[int]) -> bool:
    return bool(not admin_ids or (message.from_user and message.from_user.id in admin_ids))


def masked(value: str) -> str:
    if len(value) <= 4:
        return "*" * len(value)
    return f"{value[:2]}***{value[-2:]}"


async def start_broadcast(bot: Bot, preset_id: int) -> None:
    preset = get_preset(preset_id)
    if not preset:
        return

    subscribers = get_subscribers(limit=int(preset["limit_per_run"]))
    status.running = True
    status.stop_requested = False
    status.sent = 0
    status.errors = 0
    status.total = len(subscribers)
    stat_id = create_stat(preset_id)

    for sub in subscribers:
        if status.stop_requested:
            break
        try:
            await bot.send_message(sub["chat_id"], preset["text"], parse_mode="HTML")
            status.sent += 1
        except Exception as exc:
            status.errors += 1
            error_logger.error("chat_id=%s error=%s", sub["chat_id"], exc)
        await asyncio.sleep(float(preset["delay_seconds"]))

    status.running = False
    final_status = "stopped" if status.stop_requested else "finished"
    finish_stat(stat_id, status.sent, status.errors, final_status)


async def get_presets_text() -> str:
    rows = list_presets()
    if not rows:
        return "Пресетов пока нет."
    lines = ["📦 <b>Пресеты:</b>"]
    for row in rows:
        lines.append(
            f"ID {row['id']}: <b>{row['name']}</b> | задержка: {row['delay_seconds']}с | лимит: {row['limit_per_run']}"
        )
    return "\n".join(lines)


async def get_accounts_text() -> str:
    rows = list_accounts()
    if not rows:
        return "Аккаунтов пока нет."
    lines = ["👤 <b>Аккаунты:</b>"]
    for row in rows:
        active = "активен" if row["is_active"] else "отключен"
        lines.append(
            f"ID {row['id']}: {row['title']} | {active} | phone={row['phone'] or '-'} | api_id={row['api_id'] or '-'} | api_hash={masked(row['api_hash'] or '')}"
        )
    return "\n".join(lines)


async def main() -> None:
    init_db()
    settings = load_settings()
    bot = Bot(token=settings.bot_token)
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def cmd_start(message: Message):
        upsert_subscriber(
            chat_id=message.chat.id,
            username=message.from_user.username if message.from_user else None,
            first_name=message.from_user.first_name if message.from_user else None,
        )
        await message.answer(
            "🚀 <b>Панель управления ботом</b>\n\n"
            "Легальный режим: только подписчики/чаты с правом отправки.",
            reply_markup=main_menu,
            parse_mode="HTML",
        )

    @dp.message(F.text == "⬅️ Назад")
    async def back_handler(message: Message, state: FSMContext):
        await state.clear()
        await message.answer("Главное меню", reply_markup=main_menu)

    @dp.message(F.text == "📦 Пресеты рассылок")
    async def presets_handler(message: Message):
        await message.answer("Управление пресетами:", reply_markup=presets_menu)

    @dp.message(F.text == "➕ Создать пресет")
    async def create_preset_start(message: Message, state: FSMContext):
        if not await is_admin(message, settings.admin_ids):
            return await message.answer("Недостаточно прав.")
        await state.set_state(PresetCreate.waiting_name)
        await message.answer("Введите название пресета:")

    @dp.message(PresetCreate.waiting_name)
    async def create_preset_name(message: Message, state: FSMContext):
        await state.update_data(name=message.text.strip())
        await state.set_state(PresetCreate.waiting_text)
        await message.answer("Введите текст сообщения (HTML поддерживается):")

    @dp.message(PresetCreate.waiting_text)
    async def create_preset_text(message: Message, state: FSMContext):
        await state.update_data(text=message.text)
        await state.set_state(PresetCreate.waiting_delay)
        await message.answer("Введите задержку в секундах (например 2):")

    @dp.message(PresetCreate.waiting_delay)
    async def create_preset_delay(message: Message, state: FSMContext):
        try:
            delay = float(message.text.strip())
            if delay < 0:
                raise ValueError
        except ValueError:
            return await message.answer("Некорректная задержка, введите число >= 0")
        await state.update_data(delay=delay)
        await state.set_state(PresetCreate.waiting_limit)
        await message.answer("Введите лимит сообщений за запуск (например 100):")

    @dp.message(PresetCreate.waiting_limit)
    async def create_preset_limit(message: Message, state: FSMContext):
        try:
            limit = int(message.text.strip())
            if limit < 1:
                raise ValueError
        except ValueError:
            return await message.answer("Некорректный лимит, введите целое число >= 1")

        data = await state.get_data()
        try:
            add_preset(data["name"], data["text"], data["delay"], limit)
        except Exception as exc:
            await message.answer(f"Ошибка сохранения пресета: {exc}")
        else:
            await message.answer("✅ Пресет создан", reply_markup=presets_menu)
        await state.clear()

    @dp.message(F.text == "📋 Список пресетов")
    async def presets_list_handler(message: Message):
        await message.answer(await get_presets_text(), parse_mode="HTML")

    @dp.message(F.text == "🗑 Удалить пресет")
    async def preset_delete_help(message: Message):
        if not await is_admin(message, settings.admin_ids):
            return await message.answer("Недостаточно прав.")
        await message.answer("Введите команду: /delpreset <id>")

    @dp.message(F.text.startswith("/delpreset"))
    async def preset_delete(message: Message):
        if not await is_admin(message, settings.admin_ids):
            return await message.answer("Недостаточно прав.")
        try:
            preset_id = int(message.text.split()[1])
            delete_preset(preset_id)
            await message.answer("Пресет удалён")
        except Exception:
            await message.answer("Пример: /delpreset 1")

    @dp.message(F.text == "➕ Добавить аккаунт")
    async def account_add_start(message: Message, state: FSMContext):
        if not await is_admin(message, settings.admin_ids):
            return await message.answer("Недостаточно прав.")
        await state.set_state(AccountCreate.waiting_title)
        await message.answer("Введите название аккаунта (ярлык):", reply_markup=accounts_menu)

    @dp.message(PresetCreate.waiting_name | PresetCreate.waiting_text | PresetCreate.waiting_delay | PresetCreate.waiting_limit)
    async def ignore_preset_menu_clicks(message: Message):
        if message.text in {"⬅️ Назад", "📦 Пресеты рассылок", "➕ Создать пресет", "📋 Список пресетов", "🗑 Удалить пресет"}:
            return

    @dp.message(AccountCreate.waiting_title)
    async def account_add_title(message: Message, state: FSMContext):
        await state.update_data(title=message.text.strip())
        await state.set_state(AccountCreate.waiting_api_id)
        await message.answer("Введите API_ID (или '-' если пока нет):")

    @dp.message(AccountCreate.waiting_api_id)
    async def account_add_api_id(message: Message, state: FSMContext):
        await state.update_data(api_id=message.text.strip().replace("-", ""))
        await state.set_state(AccountCreate.waiting_api_hash)
        await message.answer("Введите API_HASH (или '-' если пока нет):")

    @dp.message(AccountCreate.waiting_api_hash)
    async def account_add_api_hash(message: Message, state: FSMContext):
        await state.update_data(api_hash=message.text.strip().replace("-", ""))
        await state.set_state(AccountCreate.waiting_phone)
        await message.answer("Введите номер телефона (+7999...) или '-' :")

    @dp.message(AccountCreate.waiting_phone)
    async def account_add_phone(message: Message, state: FSMContext):
        data = await state.get_data()
        add_account(
            title=data.get("title", "Account"),
            api_id=data.get("api_id", ""),
            api_hash=data.get("api_hash", ""),
            phone=message.text.strip().replace("-", ""),
        )
        await state.clear()
        await message.answer(
            "✅ Аккаунт сохранен в локальной базе.\n"
            "ℹ️ В этой версии нет автоматического логина через Telethon и сессий user-аккаунтов.",
            reply_markup=accounts_menu,
        )

    @dp.message(F.text == "👤 Управление аккаунтами")
    async def accounts_handler(message: Message):
        await message.answer("Меню аккаунтов:", reply_markup=accounts_menu)

    @dp.message(F.text == "📋 Список аккаунтов")
    async def accounts_list_handler(message: Message):
        await message.answer(await get_accounts_text(), parse_mode="HTML")

    @dp.message(F.text == "❌ Удалить аккаунт")
    async def account_delete_help(message: Message):
        await message.answer("Введите команду: /delacc <id>")

    @dp.message(F.text.startswith("/delacc"))
    async def account_delete(message: Message):
        if not await is_admin(message, settings.admin_ids):
            return await message.answer("Недостаточно прав.")
        try:
            account_id = int(message.text.split()[1])
            delete_account(account_id)
            await message.answer("Аккаунт удалён")
        except Exception:
            await message.answer("Пример: /delacc 1")

    @dp.message(F.text == "🔄 Переподключить аккаунт")
    async def reconnect_help(message: Message):
        await message.answer("Введите команду: /reconnect <id>")

    @dp.message(F.text.startswith("/reconnect"))
    async def reconnect_account(message: Message):
        try:
            account_id = int(message.text.split()[1])
            if not get_account(account_id):
                return await message.answer("Аккаунт не найден")
            set_account_active(account_id, True)
            await message.answer("Аккаунт помечен как подключенный")
        except Exception:
            await message.answer("Пример: /reconnect 1")

    @dp.message(F.text == "📊 Статус аккаунта")
    async def account_status_help(message: Message):
        await message.answer("Введите команду: /accstatus <id>")

    @dp.message(F.text.startswith("/accstatus"))
    async def account_status(message: Message):
        try:
            account_id = int(message.text.split()[1])
            row = get_account(account_id)
            if not row:
                return await message.answer("Аккаунт не найден")
            await message.answer(
                f"ID: {row['id']}\n"
                f"Название: {row['title']}\n"
                f"Статус: {'активен' if row['is_active'] else 'отключен'}\n"
                f"Телефон: {row['phone'] or '-'}"
            )
        except Exception:
            await message.answer("Пример: /accstatus 1")

    @dp.message(F.text == "⚙️ Настройки")
    async def settings_handler(message: Message):
        await message.answer("Меню настроек:", reply_markup=settings_menu)

    @dp.message(F.text == "⏱ Установить задержку по умолчанию")
    async def set_delay_start(message: Message, state: FSMContext):
        await state.set_state(SettingsEdit.waiting_delay)
        await message.answer("Введите default_delay (секунды, например 1.5):")

    @dp.message(SettingsEdit.waiting_delay)
    async def set_delay_value(message: Message, state: FSMContext):
        try:
            value = float(message.text.strip())
            if value < 0:
                raise ValueError
        except ValueError:
            return await message.answer("Введите число >= 0")
        set_setting("default_delay", str(value))
        await state.clear()
        await message.answer("✅ default_delay обновлён", reply_markup=settings_menu)

    @dp.message(F.text == "🔢 Установить лимит по умолчанию")
    async def set_limit_start(message: Message, state: FSMContext):
        await state.set_state(SettingsEdit.waiting_limit)
        await message.answer("Введите default_limit (целое число >= 1):")

    @dp.message(SettingsEdit.waiting_limit)
    async def set_limit_value(message: Message, state: FSMContext):
        try:
            value = int(message.text.strip())
            if value < 1:
                raise ValueError
        except ValueError:
            return await message.answer("Введите целое число >= 1")
        set_setting("default_limit", str(value))
        await state.clear()
        await message.answer("✅ default_limit обновлён", reply_markup=settings_menu)

    @dp.message(F.text == "📄 Показать настройки")
    async def show_settings(message: Message):
        default_delay = get_setting("default_delay", "1.0")
        default_limit = get_setting("default_limit", "100")
        await message.answer(
            f"Текущие настройки:\n"
            f"default_delay: {default_delay}\n"
            f"default_limit: {default_limit}"
        )

    @dp.message(F.text == "🧠 Инструменты")
    async def tools_handler(message: Message):
        await message.answer("Меню инструментов:", reply_markup=tools_menu)

    @dp.message(F.text == "🔎 Проверка чата")
    async def chat_check_help(message: Message):
        await message.answer("Введите команду: /chatcheck <chat_id>. Бот проверит доступ отправкой теста.")

    @dp.message(F.text.startswith("/chatcheck"))
    async def chat_check(message: Message):
        try:
            chat_id = int(message.text.split()[1])
            await bot.send_message(chat_id, "✅ Тест доступа от бота")
            await message.answer("Доступ есть, сообщение отправлено")
        except Exception as exc:
            await message.answer(f"Нет доступа или ошибка: {exc}")

    @dp.message(F.text == "📂 Парсер папок")
    async def folders_parser_info(message: Message):
        await message.answer(
            "В Bot API Telegram нет доступа к папкам user-аккаунта.\n"
            "Для парсинга папок нужен отдельный desktop/client сценарий с явным согласием владельца."
        )

    @dp.message(F.text == "🧰 Автопарсер чатов")
    async def chats_parser_info(message: Message):
        await message.answer(
            "В этой версии доступен только список подписчиков через /start.\n"
            "Автосбор чужих чатов и массовые рассылки не поддерживаются."
        )

    @dp.message(F.text == "🚀 Запустить рассылку")
    async def run_broadcast(message: Message):
        if not await is_admin(message, settings.admin_ids):
            return await message.answer("Недостаточно прав.")
        if status.running:
            return await message.answer("Рассылка уже запущена")
        rows = list_presets()
        if not rows:
            return await message.answer("Нет пресетов для запуска")

        preset = rows[0]
        asyncio.create_task(start_broadcast(bot, preset["id"]))
        await message.answer(f"🚀 Рассылка запущена. Используется пресет: {preset['name']}")

    @dp.message(F.text == "📊 Статус рассылок")
    async def status_handler(message: Message):
        left = max(status.total - status.sent - status.errors, 0)
        await message.answer(
            f"📊 Статус:\n"
            f"Запущено: {'Да' if status.running else 'Нет'}\n"
            f"Отправлено: {status.sent}\n"
            f"Ошибок: {status.errors}\n"
            f"Осталось: {left}"
        )

    @dp.message(F.text == "⏹ Остановить рассылку")
    async def stop_handler(message: Message):
        if not await is_admin(message, settings.admin_ids):
            return await message.answer("Недостаточно прав.")
        status.stop_requested = True
        await message.answer("⏹ Запрошена остановка рассылки")

    @dp.message(F.text == "📈 Статистика")
    async def stats_handler(message: Message):
        rows = get_last_stats(limit=10)
        if not rows:
            return await message.answer("Статистика пока пуста")
        lines = ["📈 Последние запуски:"]
        for row in rows:
            lines.append(
                f"#{row['id']} preset={row['preset_id']} status={row['status']} sent={row['sent_count']} errors={row['error_count']}"
            )
        await message.answer("\n".join(lines))

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
