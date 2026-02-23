from aiogram.types import ReplyKeyboardMarkup, KeyboardButton


def main_menu_kb(is_admin: bool = False) -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="🛒 Купить подписку"), KeyboardButton(text="🎁 Пробный период")],
        [KeyboardButton(text="👤 Мой профиль"), KeyboardButton(text="🔑 Мои ключи")],
        [KeyboardButton(text="🔗 Моя реферальная ссылка")],
        [KeyboardButton(text="🛠 Тех. поддержка")],
    ]
    if is_admin:
        keyboard.append([KeyboardButton(text="🔧 Админ-панель")])
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def admin_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📋 Заявки на оплату"), KeyboardButton(text="📊 Статистика")],
            [KeyboardButton(text="📤 Загрузить ключи"), KeyboardButton(text="🔍 Поиск юзера")],
            [KeyboardButton(text="👥 Пользователи")],
            [KeyboardButton(text="↩️ Меню пользователя")],
        ],
        resize_keyboard=True,
    )
