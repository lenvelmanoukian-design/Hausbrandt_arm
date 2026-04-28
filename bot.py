import os
import json
import sqlite3
import anthropic
from datetime import datetime
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    filters, ContextTypes, ConversationHandler
)

# ─── CONFIG ───────────────────────────────────────────────────────────────────
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "YOUR_TOKEN_HERE")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "YOUR_ANTHROPIC_KEY_HERE")
DB_PATH = "hausbrandt.db"

# ─── DATABASE ─────────────────────────────────────────────────────────────────
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS clients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        contact TEXT,
        phone TEXT,
        segment TEXT,
        notes TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        sku TEXT,
        stock INTEGER DEFAULT 0,
        unit TEXT,
        price INTEGER
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER,
        product_name TEXT,
        qty INTEGER,
        total INTEGER,
        status TEXT DEFAULT 'Pending',
        date TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(client_id) REFERENCES clients(id)
    )""")
    # Seed products if empty
    c.execute("SELECT COUNT(*) FROM products")
    if c.fetchone()[0] == 0:
        products = [
            ("Hausbrandt Espresso", "HB-ESP-250", 48, "250g bag", 4200),
            ("Hausbrandt Venezia", "HB-VEN-250", 32, "250g bag", 4500),
            ("Hausbrandt Nonnetti", "HB-NON-250", 20, "250g bag", 3900),
            ("Hausbrandt Capsules (10)", "HB-CAP-10", 85, "box", 2800),
            ("Hausbrandt Trieste", "HB-TRI-1KG", 15, "1kg bag", 14500),
        ]
        c.executemany("INSERT INTO products (name, sku, stock, unit, price) VALUES (?,?,?,?,?)", products)
    conn.commit()
    conn.close()

def get_conn():
    return sqlite3.connect(DB_PATH)

# ─── HELPERS ──────────────────────────────────────────────────────────────────
def fmt(amount):
    return f"֏{amount:,}"

def get_summary():
    conn = get_conn()
    c = conn.cursor()
    clients = c.execute("SELECT * FROM clients").fetchall()
    products = c.execute("SELECT * FROM products").fetchall()
    orders = c.execute("""
        SELECT o.*, cl.name as client_name 
        FROM orders o LEFT JOIN clients cl ON o.client_id = cl.id
    """).fetchall()
    conn.close()
    return clients, products, orders

# ─── CONVERSATION STATES ───────────────────────────────────────────────────────
(
    ADD_CLIENT_NAME, ADD_CLIENT_CONTACT, ADD_CLIENT_PHONE,
    ADD_CLIENT_SEGMENT, ADD_CLIENT_NOTES,
    ADD_ORDER_CLIENT, ADD_ORDER_PRODUCT, ADD_ORDER_QTY,
    UPDATE_STOCK_PRODUCT, UPDATE_STOCK_QTY,
) = range(10)

# ─── /start ───────────────────────────────────────────────────────────────────
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    menu = r"""☕ *Hausbrandt Armenia CRM*

Here's what I can do:

*Clients*
/clients — view all B2B clients
/addclient — add a new client

*Inventory*
/stock — check product stock
/updatestock — update stock levels

*Orders*
/orders — view all orders
/addorder — log a new sale

*Reports*
/summary — revenue & stats

*AI Assistant*
/ask \[question\] — ask anything about your business

_e.g. /ask which client ordered the most?_"""
    await update.message.reply_text(menu, parse_mode="Markdown")

# ─── CLIENTS ──────────────────────────────────────────────────────────────────
async def clients_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    conn = get_conn()
    rows = conn.execute("SELECT id, name, contact, phone, segment, notes FROM clients").fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text("No clients yet. Use /addclient to add your first one.")
        return
    msg = "👥 *B2B Clients*\n\n"
    for r in rows:
        msg += f"*{r[1]}*\n"
        if r[2]: msg += f"  Contact: {r[2]}\n"
        if r[3]: msg += f"  📞 {r[3]}\n"
        if r[4]: msg += f"  Segment: {r[4]}\n"
        if r[5]: msg += f"  _Notes: {r[5]}_\n"
        msg += "\n"
    await update.message.reply_text(msg, parse_mode="Markdown")

async def addclient_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Let's add a new client!\n\n*Business name?*", parse_mode="Markdown")
    return ADD_CLIENT_NAME

async def addclient_name(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["new_client"] = {"name": update.message.text}
    await update.message.reply_text("Contact person's full name? (or /skip)")
    return ADD_CLIENT_CONTACT

async def addclient_contact(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.message.text != "/skip":
        ctx.user_data["new_client"]["contact"] = update.message.text
    await update.message.reply_text("Phone number? (or /skip)")
    return ADD_CLIENT_PHONE

async def addclient_phone(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.message.text != "/skip":
        ctx.user_data["new_client"]["phone"] = update.message.text
    kb = ReplyKeyboardMarkup(
        [["HoReCa", "Hotel"], ["Retail", "Office"], ["Restaurant", "Other"]],
        one_time_keyboard=True, resize_keyboard=True
    )
    await update.message.reply_text("What segment?", reply_markup=kb)
    return ADD_CLIENT_SEGMENT

async def addclient_segment(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["new_client"]["segment"] = update.message.text
    await update.message.reply_text("Any notes? (blends they prefer, machine type, etc.) or /skip")
    return ADD_CLIENT_NOTES

async def addclient_notes(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.message.text != "/skip":
        ctx.user_data["new_client"]["notes"] = update.message.text
    cl = ctx.user_data["new_client"]
    conn = get_conn()
    conn.execute(
        "INSERT INTO clients (name, contact, phone, segment, notes) VALUES (?,?,?,?,?)",
        (cl.get("name"), cl.get("contact",""), cl.get("phone",""), cl.get("segment",""), cl.get("notes",""))
    )
    conn.commit()
    conn.close()
    await update.message.reply_text(
        f"✅ *{cl['name']}* added to your client list!",
        parse_mode="Markdown"
    )
    return ConversationHandler.END

# ─── STOCK ────────────────────────────────────────────────────────────────────
async def stock_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    conn = get_conn()
    rows = conn.execute("SELECT name, sku, stock, unit, price FROM products ORDER BY name").fetchall()
    conn.close()
    msg = "📦 *Inventory*\n\n"
    for r in rows:
        warning = " ⚠️ LOW" if r[2] < 20 else ""
        msg += f"*{r[0]}*{warning}\n"
        msg += f"  SKU: `{r[1]}` | Stock: *{r[2]} {r[3]}* | {fmt(r[4])}\n\n"
    await update.message.reply_text(msg, parse_mode="Markdown")

async def updatestock_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    conn = get_conn()
    products = conn.execute("SELECT id, name, stock FROM products").fetchall()
    conn.close()
    msg = "Which product to update?\n\n"
    for p in products:
        msg += f"  /upd{p[0]} — {p[1]} (current: {p[2]})\n"
    await update.message.reply_text(msg)

async def upd_product(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    prod_id = int(update.message.text.replace("/upd", "").strip())
    conn = get_conn()
    prod = conn.execute("SELECT name FROM products WHERE id=?", (prod_id,)).fetchone()
    conn.close()
    if not prod:
        await update.message.reply_text("Product not found.")
        return
    ctx.user_data["update_stock_id"] = prod_id
    ctx.user_data["update_stock_name"] = prod[0]
    await update.message.reply_text(f"New stock quantity for *{prod[0]}*?", parse_mode="Markdown")

async def upd_stock_qty(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        qty = int(update.message.text)
    except ValueError:
        await update.message.reply_text("Please enter a number.")
        return
    prod_id = ctx.user_data.get("update_stock_id")
    name = ctx.user_data.get("update_stock_name")
    conn = get_conn()
    conn.execute("UPDATE products SET stock=? WHERE id=?", (qty, prod_id))
    conn.commit()
    conn.close()
    await update.message.reply_text(f"✅ *{name}* stock updated to *{qty}*", parse_mode="Markdown")
    ctx.user_data.clear()

# ─── ORDERS ───────────────────────────────────────────────────────────────────
async def orders_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    conn = get_conn()
    rows = conn.execute("""
        SELECT o.id, cl.name, o.product_name, o.qty, o.total, o.status, o.date
        FROM orders o LEFT JOIN clients cl ON o.client_id = cl.id
        ORDER BY o.id DESC LIMIT 20
    """).fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text("No orders yet. Use /addorder to log your first sale.")
        return
    msg = "📋 *Recent Orders*\n\n"
    for r in rows:
        status_icon = "✅" if r[5] == "Delivered" else "🕐"
        msg += f"{status_icon} *#{r[0]}* — {r[1] or 'Unknown'}\n"
        msg += f"  {r[2]} × {r[3]} = *{fmt(r[4])}*\n"
        msg += f"  {r[5]} · {r[6][:10]}\n\n"
    await update.message.reply_text(msg, parse_mode="Markdown")

async def addorder_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    conn = get_conn()
    clients = conn.execute("SELECT id, name FROM clients").fetchall()
    conn.close()
    if not clients:
        await update.message.reply_text("No clients yet! Use /addclient first.")
        return ConversationHandler.END
    ctx.user_data["clients_list"] = clients
    msg = "Which client is this order for?\n\n"
    for cl in clients:
        msg += f"  /cl{cl[0]} — {cl[1]}\n"
    await update.message.reply_text(msg)
    return ADD_ORDER_CLIENT

async def addorder_client(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    client_id = int(update.message.text.replace("/cl", "").strip())
    ctx.user_data["order_client_id"] = client_id
    conn = get_conn()
    products = conn.execute("SELECT id, name, price FROM products").fetchall()
    conn.close()
    ctx.user_data["products_list"] = products
    msg = "Which product?\n\n"
    for p in products:
        msg += f"  /pr{p[0]} — {p[1]} ({fmt(p[2])})\n"
    await update.message.reply_text(msg)
    return ADD_ORDER_PRODUCT

async def addorder_product(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    prod_id = int(update.message.text.replace("/pr", "").strip())
    conn = get_conn()
    prod = conn.execute("SELECT name, price FROM products WHERE id=?", (prod_id,)).fetchone()
    conn.close()
    ctx.user_data["order_product"] = prod[0]
    ctx.user_data["order_price"] = prod[1]
    await update.message.reply_text(f"How many units of *{prod[0]}*?", parse_mode="Markdown")
    return ADD_ORDER_QTY

async def addorder_qty(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        qty = int(update.message.text)
    except ValueError:
        await update.message.reply_text("Please enter a number.")
        return ADD_ORDER_QTY
    total = qty * ctx.user_data["order_price"]
    conn = get_conn()
    conn.execute(
        "INSERT INTO orders (client_id, product_name, qty, total, status, date) VALUES (?,?,?,?,?,?)",
        (ctx.user_data["order_client_id"], ctx.user_data["order_product"],
         qty, total, "Pending", datetime.now().strftime("%Y-%m-%d"))
    )
    # Reduce stock
    conn.execute(
        "UPDATE products SET stock = stock - ? WHERE name = ?",
        (qty, ctx.user_data["order_product"])
    )
    conn.commit()
    conn.close()
    await update.message.reply_text(
        f"✅ Order logged!\n\n*{ctx.user_data['order_product']}* × {qty}\nTotal: *{fmt(total)}*\nStatus: Pending",
        parse_mode="Markdown"
    )
    ctx.user_data.clear()
    return ConversationHandler.END

# ─── SUMMARY ─────────────────────────────────────────────────────────────────
async def summary_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    conn = get_conn()
    total_revenue = conn.execute("SELECT COALESCE(SUM(total),0) FROM orders").fetchone()[0]
    total_orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    pending = conn.execute("SELECT COUNT(*) FROM orders WHERE status='Pending'").fetchone()[0]
    total_clients = conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
    low_stock = conn.execute("SELECT COUNT(*) FROM products WHERE stock < 20").fetchone()[0]
    top_client = conn.execute("""
        SELECT cl.name, SUM(o.total) as rev FROM orders o
        JOIN clients cl ON o.client_id = cl.id
        GROUP BY cl.id ORDER BY rev DESC LIMIT 1
    """).fetchone()
    conn.close()
    msg = f"""📊 *Business Summary*

💰 Total Revenue: *{fmt(total_revenue)}*
📦 Total Orders: *{total_orders}* ({pending} pending)
👥 Active Clients: *{total_clients}*
⚠️ Low Stock SKUs: *{low_stock}*
"""
    if top_client:
        msg += f"🏆 Top Client: *{top_client[0]}* ({fmt(top_client[1])})\n"
    await update.message.reply_text(msg, parse_mode="Markdown")

# ─── AI ASSISTANT ─────────────────────────────────────────────────────────────
async def ask_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    question = " ".join(ctx.args)
    if not question:
        await update.message.reply_text("Usage: /ask [your question]\n\nExample: /ask which client ordered the most?")
        return

    clients, products, orders = get_summary()

    system = f"""You are a business assistant for Hausbrandt Armenia (premium Italian coffee distributor in Yerevan, Armenia).
Current data:
CLIENTS: {json.dumps(clients)}
PRODUCTS: {json.dumps(products)}
ORDERS: {json.dumps(orders)}
Answer concisely. Use AMD (֏) for prices. Keep responses short for Telegram."""

    await update.message.reply_text("🤔 Thinking...")
    try:
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        response = client.messages.create(
            model="claude-opus-4-5",
            max_tokens=500,
            system=system,
            messages=[{"role": "user", "content": question}]
        )
        reply = response.content[0].text
        await update.message.reply_text(f"🤖 {reply}")
    except Exception as e:
        await update.message.reply_text(f"Sorry, AI assistant error: {str(e)}")

# ─── CANCEL ───────────────────────────────────────────────────────────────────
async def cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text("Cancelled. Back to /start")
    return ConversationHandler.END

# ─── MAIN ─────────────────────────────────────────────────────────────────────
def main():
    init_db()
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    # Add client conversation
    add_client_conv = ConversationHandler(
        entry_points=[CommandHandler("addclient", addclient_start)],
        states={
            ADD_CLIENT_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, addclient_name)],
            ADD_CLIENT_CONTACT: [MessageHandler(filters.TEXT, addclient_contact)],
            ADD_CLIENT_PHONE: [MessageHandler(filters.TEXT, addclient_phone)],
            ADD_CLIENT_SEGMENT: [MessageHandler(filters.TEXT & ~filters.COMMAND, addclient_segment)],
            ADD_CLIENT_NOTES: [MessageHandler(filters.TEXT, addclient_notes)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    # Add order conversation
    add_order_conv = ConversationHandler(
        entry_points=[CommandHandler("addorder", addorder_start)],
        states={
            ADD_ORDER_CLIENT: [MessageHandler(filters.Regex(r"^/cl\d+$"), addorder_client)],
            ADD_ORDER_PRODUCT: [MessageHandler(filters.Regex(r"^/pr\d+$"), addorder_product)],
            ADD_ORDER_QTY: [MessageHandler(filters.TEXT & ~filters.COMMAND, addorder_qty)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("clients", clients_cmd))
    app.add_handler(CommandHandler("stock", stock_cmd))
    app.add_handler(CommandHandler("updatestock", updatestock_start))
    app.add_handler(CommandHandler("orders", orders_cmd))
    app.add_handler(CommandHandler("summary", summary_cmd))
    app.add_handler(CommandHandler("ask", ask_cmd))
    app.add_handler(add_client_conv)
    app.add_handler(add_order_conv)

    # Dynamic stock update handlers
    app.add_handler(MessageHandler(filters.Regex(r"^/upd\d+$"), upd_product))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, upd_stock_qty))

    print("🚀 Hausbrandt Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()
