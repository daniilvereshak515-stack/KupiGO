import asyncio
import os
import sqlite3
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message, CallbackQuery, ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardRemove
)
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)
BOT_NAME = "KupiGO"

if not TOKEN:
    raise RuntimeError("Укажите BOT_TOKEN в файле .env")

bot = Bot(TOKEN)
dp = Dispatcher()
DB = "kupigo.sqlite3"

def init_db():
    with sqlite3.connect(DB) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                username TEXT,
                phone TEXT,
                store TEXT,
                items TEXT,
                photo_id TEXT,
                address TEXT,
                budget TEXT,
                payment TEXT,
                comment TEXT,
                status TEXT DEFAULT 'Новый',
                created_at TEXT,
                district TEXT DEFAULT '',
                delivery_price INTEGER DEFAULT 0,
                distance_km REAL DEFAULT 0,
                store_address TEXT DEFAULT ''
            )
        """)

        columns = [row[1] for row in con.execute(
            "PRAGMA table_info(orders)"
        ).fetchall()]

        new_columns = {
            "district": "TEXT DEFAULT ''",
            "delivery_price": "INTEGER DEFAULT 0",
            "distance_km": "REAL DEFAULT 0",
            "store_address": "TEXT DEFAULT ''"
        }

        for name, definition in new_columns.items():
            if name not in columns:
                con.execute(
                    f"ALTER TABLE orders ADD COLUMN {name} {definition}"
                )
DISTRICT_PRICES = {
    "Центрально-Городской": 80,
    "Саксаганский": 100,
    "Металлургический": 80,
    "Долгинцевский": 100,
    "Покровский": 150,
    "Терновский": 200,
    "Ингулецкий": 200
}


def calculate_delivery(district, distance):
    base_price = DISTRICT_PRICES.get(district, 0)

    if distance <= 3:
        extra = 0
    elif distance <= 5:
        extra = 10
    elif distance <= 10:
        extra = 40
    elif distance <= 15:
        extra = 90
    else:
        extra = 90 + (distance - 15) * 10

    return round(base_price + extra)
    
def save_order(data, user):
district = data.get(“district”, “”)
delivery_price = calculate_delivery(district, 0)

with sqlite3.connect(DB) as con:
    cur = con.execute("""
        INSERT INTO orders
        (user_id, username, phone, store, items, photo_id, address,
         budget, payment, comment, created_at, district,
         delivery_price, distance_km, store_address)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        user.id, user.username or "",
        data.get("phone", ""),
        data.get("store", ""),
        data.get("items", ""),
        data.get("photo_id", ""),
        data.get("address", ""),
        data.get("budget", ""),
        data.get("payment", ""),
        data.get("comment", ""),
        datetime.now().strftime("%d.%m.%Y %H:%M"),
        district,
        delivery_price,
        0,
        ""
    ))
    return cur.lastrowid

class Order(StatesGroup):
    store = State()
    items = State()
    photo = State()
    address = State()
    district = State()
    phone = State()
    budget = State()
    payment = State()
    comment = State()
class AdminOrder(StatesGroup):
    store_address = State()
    distance = State()
    
def main_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🛒 Заказать продукты")],
            [KeyboardButton(text="📞 Заказать по телефону")],
            [KeyboardButton(text="📦 Мои заказы"), KeyboardButton(text="💰 Цены")],
            [KeyboardButton(text="ℹ️ О сервисе"), KeyboardButton(text="☎️ Поддержка")]
        ],
        resize_keyboard=True
    )

def phone_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Отправить номер телефона", request_contact=True)],
                  [KeyboardButton(text="Отмена")]],
        resize_keyboard=True,
        one_time_keyboard=True
    )

def cancel_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Отмена")]],
        resize_keyboard=True
    )

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Привет! 👋 Это KupiGO — сервис закупки и доставки продуктов по Кривому Рогу.\n\n"
        "Отправь список покупок или фото списка — мы закупим и доставим.\n"
        "Приём заявок доступен круглосуточно. Выполнение заказа согласовывается с оператором.",
        reply_markup=main_menu()
    )

@dp.message(Command("myid"))
async def myid(message: Message):
    await message.answer(f"Твой Telegram ID: `{message.from_user.id}`", parse_mode="Markdown")

@dp.message(F.text == "🛒 Заказать продукты")
async def new_order(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(Order.store)
    await message.answer(
        "В каком магазине купить продукты? Напиши название (например, АТБ, Сільпо, VARUS) "
        "или укажи «любой».",
        reply_markup=cancel_keyboard()
    )

@dp.message(Order.store)
async def get_store(message: Message, state: FSMContext):
    if message.text == "Отмена":
        await state.clear()
        return await message.answer("Заказ отменён.", reply_markup=main_menu())
    await state.update_data(store=message.text.strip())
    await state.set_state(Order.items)
    await message.answer("Напиши список продуктов одним сообщением. Если списка нет в тексте, нажми «Пропустить» и отправь фото на следующем шаге.")

@dp.message(Order.items)
async def get_items(message: Message, state: FSMContext):
    if message.text == "Отмена":
        await state.clear()
        return await message.answer("Заказ отменён.", reply_markup=main_menu())
    items = "" if message.text == "Пропустить" else (message.text or "")
    await state.update_data(items=items)
    await state.set_state(Order.photo)
    await message.answer("Можешь отправить фото списка или написать «Нет фото».")

@dp.message(Order.photo)
async def get_photo(message: Message, state: FSMContext):
    if message.text == "Отмена":
        await state.clear()
        return await message.answer("Заказ отменён.", reply_markup=main_menu())
    photo_id = message.photo[-1].file_id if message.photo else ""
    await state.update_data(photo_id=photo_id)
    await state.set_state(Order.address)
    await message.answer("Укажи адрес доставки в Кривом Роге (улица, дом, подъезд/квартира при необходимости).")

@dp.message(Order.address)
async def get_address(message: Message, state: FSMContext):
    if message.text == "Отмена":
        await state.clear()
        return await message.answer("Заказ отменён.", reply_markup=main_menu())

    await state.update_data(address=message.text.strip())
    await state.set_state(Order.district)
    print("KUPIGO: ПЕРЕХОД К ВЫБОРУ РАЙОНА")
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Центрально-Городской")],
            [KeyboardButton(text="Саксаганский")],
            [KeyboardButton(text="Металлургический")],
            [KeyboardButton(text="Долгинцевский")],
            [KeyboardButton(text="Покровский")],
            [KeyboardButton(text="Терновский")],
            [KeyboardButton(text="Ингулецкий")],
            [KeyboardButton(text="Отмена")]
        ],
        resize_keyboard=True
    )

    await message.answer("Выбери район доставки:", reply_markup=kb)
@dp.message(Order.district)
async def get_district(message: Message, state: FSMContext):
    if message.text == "Отмена":
        await state.clear()
        return await message.answer("Заказ отменён.", reply_markup=main_menu())

    districts = [
        "Центрально-Городской",
        "Саксаганский",
        "Металлургический",
        "Долгинцевский",
        "Покровский",
        "Терновский",
        "Ингулецкий"
    ]

    if message.text not in districts:
        return await message.answer("Пожалуйста, выбери район кнопкой.")

    await state.update_data(district=message.text)
    await state.set_state(Order.phone)

    await message.answer(
        "Отправь номер телефона кнопкой ниже или напиши его сообщением.",
        reply_markup=phone_keyboard()
    )
@dp.message(Order.phone)
async def get_phone(message: Message, state: FSMContext):
    if message.text == "Отмена":
        await state.clear()
        return await message.answer("Заказ отменён.", reply_markup=main_menu())
    phone = message.contact.phone_number if message.contact else (message.text or "").strip()
    await state.update_data(phone=phone)
    await state.set_state(Order.budget)
    await message.answer("Какой примерный бюджет закупки? Напиши сумму в грн или «не ограничен».", reply_markup=cancel_keyboard())

@dp.message(Order.budget)
async def get_budget(message: Message, state: FSMContext):
    if message.text == "Отмена":
        await state.clear()
        return await message.answer("Заказ отменён.", reply_markup=main_menu())
    await state.update_data(budget=message.text.strip())
    await state.set_state(Order.payment)
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Наличные"), KeyboardButton(text="Перевод на карту")],
                  [KeyboardButton(text="Отмена")]],
        resize_keyboard=True
    )
    await message.answer("Как удобнее оплатить?", reply_markup=kb)

@dp.message(Order.payment)
async def get_payment(message: Message, state: FSMContext):
    if message.text == "Отмена":
        await state.clear()
        return await message.answer("Заказ отменён.", reply_markup=main_menu())
    await state.update_data(payment=message.text.strip())
    await state.set_state(Order.comment)
    await message.answer("Комментарий или пожелания (например, чем заменить товар). Если нет — напиши «Нет».", reply_markup=cancel_keyboard())

@dp.message(Order.comment)
async def finish_order(message: Message, state: FSMContext):
if message.text == “Отмена”:
await state.clear()
return await message.answer(“Заказ отменён.”, reply_markup=main_menu())

await state.update_data(comment=message.text.strip())
data = await state.get_data()
delivery_price = calculate_delivery(data.get("district", ""), 0)
order_id = save_order(data, message.from_user)
await state.clear()
await message.answer(
    f"✅ Заказ №{order_id} принят!\n\n"
    f"Район: {data.get('district')}\n"
    f"Доставка: {delivery_price} грн\n\n"
    "Мы свяжемся с тобой для подтверждения заказа.",
    reply_markup=main_menu()
)
if ADMIN_ID:
    username = f"@{message.from_user.username}" if message.from_user.username else "не указан"
    text = (
        f"🛒 НОВЫЙ ЗАКАЗ KupiGO №{order_id}\n"
        f"Клиент: {message.from_user.full_name} ({username})\n"
        f"Телефон: {data.get('phone')}\n"
        f"Магазин: {data.get('store')}\n"
        f"Список: {data.get('items') or 'См. фото/уточнить'}\n"
        f"Адрес: {data.get('address')}\n"
        f"Район: {data.get('district')}\n"
        f"Доставка: {delivery_price} грн\n"
        f"Бюджет: {data.get('budget')}\n"
        f"Оплата: {data.get('payment')}\n"
        f"Комментарий: {data.get('comment')}\n"
        f"Время: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🟢 Принять заказ", callback_data=f"status:{order_id}:Принят")],
        [InlineKeyboardButton(text="🛒 Собирается", callback_data=f"status:{order_id}:Собирается")],
        [InlineKeyboardButton(text="🚗 Курьер выехал", callback_data=f"status:{order_id}:В пути")],
        [InlineKeyboardButton(text="✅ Выполнен", callback_data=f"status:{order_id}:Выполнен")]
    ])
    await bot.send_message(ADMIN_ID, text, reply_markup=keyboard)
    if data.get("photo_id"):
        await bot.send_photo(
            ADMIN_ID,
            data["photo_id"],
            caption=f"Фото списка к заказу №{order_id}"
        )
        await bot.send_message(ADMIN_ID, text, reply_markup=keyboard)
        if data.get("photo_id"):
            await bot.send_photo(ADMIN_ID, data["photo_id"], caption=f"Фото списка к заказу №{order_id}")
@dp.callback_query(F.data.startswith("status:"))
async def change_order_status(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа", show_alert=True)
        return

    _, order_id, status = callback.data.split(":", 2)

    with sqlite3.connect(DB) as con:
        row = con.execute(
            "SELECT user_id FROM orders WHERE id = ?",
            (int(order_id),)
        ).fetchone()

        con.execute(
            "UPDATE orders SET status = ? WHERE id = ?",
            (status, int(order_id))
        )

    messages = {
        "Принят": "🟢 Ваш заказ принят!",
        "Собирается": "🛒 Ваш заказ собирается!",
        "В пути": "🚗 Курьер уже выехал к вам!",
        "Выполнен": "✅ Ваш заказ выполнен! Спасибо!"
    }

    if row:
        try:
            await bot.send_message(
                row[0],
                messages.get(status, f"Статус заказа: {status}")
            )
        except Exception as e:
            print(f"Ошибка уведомления клиента: {e}")

    await callback.answer("Статус обновлён!")

    if status == "Принят":
        await state.update_data(order_id=int(order_id))
        await state.set_state(AdminOrder.store_address)
        await callback.message.answer(
            f"Заказ №{order_id} принят.\n"
            "📍 Введи адрес магазина, откуда будет собираться заказ:"
        )
    else:
        await callback.message.answer(
            f"Заказ №{order_id}: статус изменён на «{status}»"
        )
      @dp.message(AdminOrder.store_address)
async def get_store_address(message: Message, state: FSMContext):
    await state.update_data(store_address=message.text.strip())
    await state.set_state(AdminOrder.distance)
    await message.answer("📏 Введи расстояние до клиента в километрах:")


@dp.message(AdminOrder.distance)
async def get_order_distance(message: Message, state: FSMContext):
    try:
        distance = float(message.text.replace(",", "."))
        if distance < 0:
            raise ValueError
    except ValueError:
        await message.answer("Введи корректное расстояние, например 4 или 7.5.")
        return

    data = await state.get_data()
    order_id = data["order_id"]
    store_address = data["store_address"]

    with sqlite3.connect(DB) as con:
        row = con.execute(
            "SELECT user_id, district FROM orders WHERE id = ?",
            (order_id,)
        ).fetchone()

        if not row:
            await state.clear()
            await message.answer("Заказ не найден.")
            return

        delivery_price = calculate_delivery(row[1], distance)

        con.execute(
            """UPDATE orders
            SET store_address = ?, distance_km = ?, delivery_price = ?
            WHERE id = ?""",
            (store_address, distance, delivery_price, order_id)
        )

    await bot.send_message(
        row[0],
        f"📦 Заказ №{order_id}\n"
        f"📍 Магазин: {store_address}\n"
        f"📏 Расстояние: {distance} км\n"
        f"🚗 Новая стоимость доставки: {delivery_price} грн"
    )

    await state.clear()
    await message.answer(
        f"✅ Данные сохранены!\n"
        f"Заказ №{order_id}\n"
        f"Расстояние: {distance} км\n"
        f"Доставка: {delivery_price} грн"
    )  
@dp.message(F.text == "📞 Заказать по телефону")
async def phone_order(message: Message):
    await message.answer("Позвони оператору и продиктуй список покупок. Номер телефона для связи добавим после настройки администратора.")

@dp.message(F.text == "📦 Мои заказы")
async def my_orders(message: Message):
    with sqlite3.connect(DB) as con:
        rows = con.execute(
            "SELECT id, status, created_at FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",
            (message.from_user.id,)
        ).fetchall()
    if not rows:
        return await message.answer("У тебя пока нет заказов.")
    text = "📦 Твои последние заказы:\n" + "\n".join(
        f"№{r[0]} — {r[1]} ({r[2]})" for r in rows
    )
    await message.answer(text)

@dp.message(F.text == "💰 Цены")
async def prices(message: Message):
    await message.answer(
        "💰 Стоимость закупки и доставки согласовывается перед выполнением заказа.\n"
        "Тарифы можно изменить после запуска сервиса."
    )

@dp.message(F.text == "ℹ️ О сервисе")
async def about(message: Message):
    await message.answer(
        "KupiGO — сервис закупки и доставки продуктов по Кривому Рогу.\n"
        "Ты отправляешь список, мы покупаем и доставляем. Приём заявок — круглосуточно."
    )

@dp.message(F.text == "☎️ Поддержка")
async def support(message: Message):
    await message.answer("Напиши сюда свой вопрос — оператор ответит, как только увидит сообщение.")

@dp.message()
async def fallback(message: Message):
    await message.answer("Выбери действие в меню ниже или нажми «🛒 Заказать продукты».", reply_markup=main_menu())

async def main():
    init_db()
    print("KupiGO bot started")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
