# VPN Bot — Telegram бот для продажи VLESS-ключей

## Быстрый старт

### 1. Настройка `.env`

```env
BOT_TOKEN=ваш_токен
DATABASE_URL=postgresql+asyncpg://vpnbot:vpnbot@db:5432/vpnbot
ADMIN_IDS=123456789,987654321
CARD_NUMBER=0000000000000000
SUBSCRIPTION_PRICE=150
```

### 2. Запуск через Docker

```bash
docker-compose up -d --build
```

### 3. Запуск без Docker

```bash
pip install -r requirements.txt
# Убедитесь, что PostgreSQL запущен и DATABASE_URL верный
python -m bot.main
```

## Возможности

### Пользователь
- 🛒 Покупка подписки (30 дней, whitelist 45 ГБ + обычный VPN безлимит)
- 🎁 Пробный период (3 дня, whitelist 5 ГБ + обычный VPN безлимит)
- 👤 Профиль с информацией о подписке
- 🔑 Просмотр VLESS-ключей
- 👥 Реферальная программа (+14 дней за оплатившего реферала)

### Админ
- 📋 Подтверждение/отклонение заявок на оплату
- 📤 Загрузка VLESS-ключей (whitelist / обычный)
- 📊 Статистика (пользователи, продажи, пул ключей)
- 👥 Управление пользователями
- ⚙️ Настройки (цена, номер карты)
- 📢 Рассылка всем пользователям

## Структура

```
bot/
├── config.py           # Конфигурация из .env
├── main.py             # Точка входа
├── db/
│   ├── database.py     # Async engine + sessions
│   └── models.py       # SQLAlchemy модели
├── handlers/
│   ├── start.py        # /start + реферальные ссылки
│   ├── buy.py          # Покупка + пробник
│   ├── profile.py      # Профиль + ключи + рефералы
│   └── admin.py        # Админ-панель
├── keyboards/
│   ├── inline.py       # Inline-клавиатуры
│   └── reply.py        # Reply-клавиатуры
├── middlewares/
│   └── db.py           # DB session + user middleware
└── services/
    ├── payment.py      # Логика оплат
    ├── subscription.py # Логика подписок
    └── vless.py        # Управление пулом ключей
```
"# bot_VSX" 
