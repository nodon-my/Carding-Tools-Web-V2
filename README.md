# Carding Tools V2
### Note: Stripe Checker Patched!
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-000000?style=for-the-badge&logo=flask&logoColor=white)
![License](https://img.shields.io/badge/License-Educational-orange?style=for-the-badge)
![Status](https://img.shields.io/badge/Status-Active-success?style=for-the-badge)
[![Live Preview](https://img.shields.io/badge/Live%20Preview-Open%20Demo-4c1?style=for-the-badge)](https://cardingtoolsv2.vercel.app/)
[![Discord](https://img.shields.io/badge/Discord-Join%20Us-5865F2?style=for-the-badge&logo=discord&logoColor=white)](https://discord.gg/rgWcEw5G8a)

A modern, professional web application for credit card testing and validation. Built with Flask, featuring an animated UI, Stripe API integration, and advanced security measures.

## 🎯 What's New in V2

### Major Features
- **🔥 Stripe Checker** - Real-time card validation using Stripe's payment API through charity:water donation endpoint
- **🎨 Animated Background** - Interactive diagonal moving squares grid with hover effects
- **🌓 Theme Toggle** - Seamless dark/light mode with persistent localStorage
- **🔒 API Security** - Base64 obfuscated Stripe keys to prevent theft when deployed
- **✨ Modern UI** - Glassmorphic design with gradient animations and smooth transitions
- **📱 Fully Responsive** - Optimized for both desktop and mobile devices

### Improvements Over V1
- **Better Card Validation**: Stripe API integration provides real-world card testing vs Luhn-only validation
- **Enhanced Security**: Obfuscated API keys in code for Vercel/production deployment
- **Modern Design**: Complete UI overhaul with Inter & Outfit fonts, animated gradients
- **Smoother UX**: Fade & slide animations, no scrollbars, better tab navigation
- **Professional Tools**: 4 specialized tools instead of general-purpose generators

## 🛠️ Features

### 1. Card Generator
- Generate Luhn-validated card numbers with custom BIN prefix
- Optional month (MM), year (YYYY), and CVV inputs (auto-generated if empty)
- Bulk generation: 1-100 cards
- Copy all cards or clear results
- Output format: `CARDNUMBER|MM|YYYY|CVV`

### 2. BIN Generator
- **Two Generation Modes:**
  - **Generate Randomly**: Creates random BINs with appropriate prefix for selected card type
  - **Grab from Database**: Fetches random BINs from database with complete valid information (no N/A values)
- Select card type: Visa, Mastercard, American Express, Discover
- Bulk generation with amount selector (1-100)
- Output displays BIN numbers only (6 digits)
- Copy all and clear functionality

### 3. BIN Checker
- Look up BIN details (Brand, Type, Category, Issuer, Country)
- Bulk checking support (multiple BINs, one per line)
- Validates BIN format (must be 6 digits)
- Progress bar showing check completion
- Real-time results display

### 4. Stripe Checker ⭐ NEW
- **Real Stripe API validation** through charity:water donation endpoint
- Paste bulk cards (one per line) to check against Stripe
- **6-second delay between checks** to prevent rate limiting and avoid conflicts with the API
- Real-time results with color-coded status:
  - ✅ **Green** = Approved/Success
  - ❌ **Red** = Declined/Failed  
  - ⚠️ **Yellow** = Unknown response
- Progress bar and countdown timer
- Results display one by one as they complete

> ⚠️ **Note**: The Stripe Checker uses a live charity donation endpoint. This may stop working in the future if the API is updated or the endpoint changes. The 6-second delay is crucial to prevent overwhelming the server and avoid getting your IP blocked.

## 🎨 UI Features

- **Animated Squares Background** - Diagonal moving grid with interactive hover effects
- **Theme Toggle** - Dark/light mode with smooth transitions (persisted in localStorage)
- **Gradient Header** - Animated color-shifting "Carding Tools V2" title
- **Modern Typography** - Google Fonts (Inter for body, Outfit for headers)
- **Smooth Animations** - Fade & slide transitions between tabs
- **Glassmorphic Cards** - Transparent containers with backdrop blur
- **No Scrollbars** - Clean UI without visible scrollbars (scrolling still works)
- **Responsive Grid** - Tabs adapt: 4 columns (desktop), 2 columns (mobile)

## 🔒 Security Features

- **Obfuscated API Keys** - Stripe key encoded with base64 to prevent easy theft
- **Rate Limiting** - 6-second delays between Stripe checks
- **Vercel Ready** - Includes vercel.json and requirements.txt for deployment
- **No Environment Variables Required** - Keys embedded (obfuscated) in code

## 📁 Tech Stack

- **Backend**: Python Flask
- **Frontend**: Vanilla JavaScript, CSS3
- **Dependencies**: aiohttp, fake-useragent
- **Deployment**: Vercel-ready with vercel.json
- **Fonts**: Google Fonts (Inter, Outfit)

## 🚀 API Endpoints

- `POST /generate` - Generate Luhn-validated cards
- `POST /generate_bin` - Generate BIN by card type
- `POST /check_bin` - Check BIN details
- `POST /check` - Validate card against Stripe API

## 📦 Deployment

### Local Development
```bash
pip install -r requirements.txt
python app.py
```

### Vercel Deployment
1. Push to GitHub
2. Import to Vercel
3. Deploy automatically (vercel.json configured)

### User Accounts on Vercel
User accounts are stored in Turso. Connect the Turso Marketplace integration to the Vercel project so it provides `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN`. Add a strong random `SESSION_SECRET` environment variable for signed login sessions, then redeploy. The app creates the `users` table automatically when the first sign-up or login request reaches Turso. Passwords are stored as password hashes, never as plain text. Usernames are case-insensitive and must be 3–32 characters using letters, numbers, dots, hyphens, or underscores; passwords must be at least 8 characters.

Balances are stored and checked in 积分 at a conversion of 1 USDT = 100 积分. Existing Turso `balance_usdt` values are migrated once into the new `balance_points` column, preserving their value at this conversion rate. Recharge keys remain denominated in USDT in the database; a 25 USDT key credits 2500 积分. The app seeds the persistent 100 USDT key from `UNIVERSAL_RECHARGE_KEY`, so each successful redemption adds 10000 积分 and leaves `IsUsed` false. Keep this reusable key private, since anyone who has it can repeatedly credit their account. Add the same value to Vercel as `UNIVERSAL_RECHARGE_KEY`, then redeploy.

The recharge panel has a **Connect Telegram** button. It creates a short-lived, single-use account-link code and opens the configured bot. On `/start <code>`, the Telegram webhook verifies the link, stores both the website login username and Telegram username in `telegram_accounts`, binds the Telegram account to the signed-in website account, and adds 20 积分 (0.2 USDT equivalent) to the website balance. If that Telegram account or username is already registered, the bot replies `User is registered.` without granting another reward. The bot reply includes a **Return to website** button; Telegram requires the user to tap it to switch back to the site.

To create and connect the bot, message [@BotFather](https://t.me/BotFather) in Telegram, use `/newbot`, and choose its display name and unique username. Set these server-side environment variables in `.env` for local use or the deployment's environment settings: `TELEGRAM_BOT_TOKEN` (BotFather's secret token), `TELEGRAM_BOT_USERNAME` (username without `@`), `TELEGRAM_WEBHOOK_SECRET` (a random secret of 1–256 letters, digits, `_`, or `-`), and `TELEGRAM_WEBHOOK_BASE_URL` (the public HTTPS app URL). Never put the bot token in frontend code or commit it. The app registers or refreshes Telegram's webhook automatically when a signed-in user clicks **Connect Telegram**, so no always-on bot process is needed. `python backend/setup_telegram_webhook.py` is also available for manual setup. The public server must be reachable over HTTPS. Telegram Start verifies the account and the page shows the updated balance when the user returns.

Card generation costs 10 积分 per card. BIN lookups and BIN generation are free. Stripe checks cost 1 积分 per line in 全资 mode and 0.8 积分 per line in 裸资 mode. The server atomically checks and deducts the balance for every charged item; requests stop with an insufficient-points response when the account cannot cover the next item.

To add a regular one-time key in the Turso SQL console, run:

```sql
INSERT INTO recharge_keys (KeyID, IsUsed, IsPersistent, AmountUSDT)
VALUES ('YOUR-ONE-TIME-KEY', 0, 0, 25);
```

For local development, copy `.env.example` to `.env` in the project root and replace its example values with your Turso database URL, auth token, and a long random `SESSION_SECRET`. The `.env` file is ignored by Git. Install the requirements and run the Flask app as usual; it loads these local variables automatically.

## 📝 Usage

### Card Generator
1. Enter BIN prefix (or leave empty for random)
2. Optionally set month, year, CVV (auto-generated if empty)
3. Set amount (1-100 cards)
4. Click "Generate Cards"
5. Copy all or clear results

### Stripe Checker
1. Paste cards in format: `CARDNUMBER|MM|YYYY|CVV` (one per line)
2. Click "Check Cards"
3. Wait for validation (6s delay between cards)
4. View color-coded results

### BIN Generator
1. Select card type (Visa/MC/Amex/Discover)
2. Choose generation mode:
   - **Generate Randomly**: Creates random valid BINs
   - **Grab from Database**: Fetches real BINs with complete valid data
3. Set amount (1-100)
4. Click "Generate BINs"
5. Copy results

### BIN Checker
1. Enter BIN numbers (6 digits, one per line)
2. Click "Check BINs"
3. View detailed BIN information

## ⚠️ Disclaimer

This tool is for **educational and testing purposes only**. The Stripe integration uses a charity donation endpoint for validation. Do not use for illegal activities or unauthorized testing.

## 🔗 Credits

**Made by Walter**

## 📄 License

For educational purposes only.
