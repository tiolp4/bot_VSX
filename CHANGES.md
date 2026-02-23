# Список изменений

## Раунд 1 — базовые фиксы

### Баги
- `config.py` — включён реферальный бонус: `referral_bonus_days` был `0`, стал `14`
- `main.py` — фоновые задачи (`subscription_expiry_task`, `low_pool_alert_task`, `message_cleanup_task`) теперь стартуют **внутри `on_startup`**, после создания таблиц БД. Раньше могли запуститься до готовности БД и крашнуться
- `main.py` — уведомления об истечении подписки за 3 дня и за 1 день теперь **не пересекаются**: добавлен `lower_bound`, подписки с <1 дня не попадают в 3-дневное окно и не получают оба уведомления сразу
- `services/vless.py` — **критический фикс**: `session.bind` в SQLAlchemy 2.x всегда `None`, из-за чего `SELECT FOR UPDATE` никогда не работал на PostgreSQL — race condition при одновременном назначении ключей. Заменено на `engine.dialect.name`
- `handlers/admin.py` — убран краш `AttributeError: 'NoneType'.expires_at` при подтверждении оплаты (если подписка не нашлась, показывается `"—"`)
- `handlers/admin.py` — убран лишний DB-запрос в `send_receipt_to_user`: `payment` уже есть после `confirm_payment()`, повторный `select` был не нужен
- `handlers/support.py` — `parse_mode` для фото/документов от поддержки всегда `HTML` (раньше при отсутствии подписи у фото теги `<b>` отображались как текст)

### Мёртвые кнопки
- `keyboards/reply.py` — убраны 5 кнопок без хэндлеров из админ-меню: `📝 Пул ключей`, `👥 Пользователи`, `🔗 Привязать ключи`, `⚙️ Настройки`, `📢 Рассылка`

### Мёртвый код
- `keyboards/inline.py` — удалена `back_to_menu_kb()`: никогда не вызывалась, `callback_data="back_menu"` нигде не обрабатывался
- `db/database.py` — удалена `get_session()`: FastAPI-стиль, в боте не использовался
- `main.py` — удалена миграция `ALTER TABLE` из `on_startup`: колонки `referrer_id` и `referral_rewarded` уже объявлены в модели, `create_all` создаёт их сам
- `handlers/buy.py` — удалён дублирующий `_fmt_card` внутри `renew_with_discount`, заменён на модульный `_format_card`
- `handlers/buy.py` — убраны двойные проверки `message_limiter` в `buy_subscription` и `trial_period`: middleware уже делает это, двойной вызов удваивал счётчик

### Неиспользуемые импорты
- `handlers/buy.py` — `datetime`, `message_limiter`
- `handlers/admin.py` — `datetime`, `delete`, `release_orphaned_keys`, `validate_vless_link`, `log_admin_action`
- `handlers/profile.py` — `func`, `Subscription`
- `services/vless.py` — `datetime`, `timezone` (модульный и локальный внутри функции)
- `main.py` — `datetime`, `text`

---

## Раунд 2 — второй проход

### Критические баги
- `handlers/buy.py` — **NameError**: в `trial_period` использовалась переменная `is_admin`, которая не была определена в этой функции. Бот крашился для каждого пользователя при нажатии «🎁 Пробный период»
- `services/payment.py` — все сообщения использовали `parse_mode="Markdown"` с неэскейпнутыми username'ами. Символы `_`, `*`, `` ` `` в никах ломали форматирование. Всё переведено на HTML (`**bold**` → `<b>bold</b>`, `` `code` `` → `<code>code</code>`)

### Мёртвый код
- `services/vless.py` — удалена функция `release_orphaned_keys`: нигде не вызывалась
- `utils/security.py` — удалена функция `log_admin_action`: нигде не вызывалась; удалены пустые секции-комментарии

### Неиспользуемые импорты
- `services/payment.py` — `datetime`
- `services/subscription.py` — `datetime`, `VlessKey`
- `handlers/start.py` — `func`
- `handlers/profile.py` — `datetime`
- `tests/test_models.py` — `pytest_asyncio`
- `tests/test_subscription.py` — `datetime`, `timezone`

### Новая функциональность
- `handlers/admin.py` + `keyboards/reply.py` — добавлена кнопка **«👥 Пользователи»** с рабочим хэндлером: показывает последних 20 пользователей с их Telegram ID, username и статусом бана
