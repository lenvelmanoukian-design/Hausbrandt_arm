# ☕ Hausbrandt Armenia Telegram Bot

A CRM + AI assistant bot for managing B2B clients, inventory, and orders.

---

## Setup in 5 steps

### 1. Get your tokens

You need two things:
- **Telegram Bot Token** — from @BotFather on Telegram (`/newbot`)
- **Anthropic API Key** — from https://console.anthropic.com (for the /ask AI feature)

### 2. Deploy to Railway (free)

1. Go to https://railway.app and sign up (free)
2. Click **"New Project"** → **"Deploy from GitHub repo"**
3. Upload these files to a GitHub repo first (or use Railway's file upload)
4. Railway will auto-detect the Procfile

### 3. Set environment variables on Railway

In your Railway project → **Variables** tab, add:

```
TELEGRAM_TOKEN = your_telegram_bot_token_here
ANTHROPIC_API_KEY = your_anthropic_api_key_here
```

### 4. Deploy

Railway will automatically start the bot. Check the **Logs** tab to see:
```
🚀 Hausbrandt Bot is running...
```

### 5. Test it

Open Telegram, find your bot, send `/start`

---

## Commands

| Command | Description |
|---|---|
| `/start` | Main menu |
| `/clients` | List all B2B clients |
| `/addclient` | Add a new client (guided) |
| `/stock` | View inventory & stock levels |
| `/updatestock` | Update stock for a product |
| `/orders` | View recent orders |
| `/addorder` | Log a new sale (guided) |
| `/summary` | Revenue & business stats |
| `/ask [question]` | AI assistant with your data |

## Example /ask questions

- `/ask which client has spent the most?`
- `/ask what products are running low?`
- `/ask how much revenue this month?`
- `/ask which segment buys the most?`

---

## Local testing (optional)

```bash
pip install -r requirements.txt
export TELEGRAM_TOKEN="your_token"
export ANTHROPIC_API_KEY="your_key"
python bot.py
```

---

## Notes

- Database (`hausbrandt.db`) is created automatically on first run
- Stock decreases automatically when an order is logged
- Data persists as long as the Railway instance is running
- For permanent storage, Railway offers a PostgreSQL plugin (free tier)
