from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def confirm_buy_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Я оплатил — отправить чек", callback_data="send_receipt")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_buy")],
        ]
    )


def payment_review_kb(payment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Подтвердить", callback_data=f"pay_confirm:{payment_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Отклонить", callback_data=f"pay_reject:{payment_id}"
                ),
            ]
        ]
    )


