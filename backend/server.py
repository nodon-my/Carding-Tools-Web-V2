from flask import Flask, render_template, request, jsonify, session, redirect, url_for
import random
import asyncio
import aiohttp
import re
import csv
import base64
import os
import secrets
import json
import urllib.request
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from contextlib import contextmanager
from dotenv import load_dotenv
from fake_useragent import UserAgent
import libsql
from werkzeug.security import check_password_hash, generate_password_hash

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(PROJECT_ROOT, '.env'))

app = Flask(__name__)
app.secret_key = os.environ.get('SESSION_SECRET') or os.environ.get('SECRET_KEY')
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=bool(os.environ.get('VERCEL')),
    SESSION_COOKIE_SAMESITE='Lax',
    PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 30,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_PATH = os.path.join(BASE_DIR, '..', 'assets', 'bin_database.csv')

USERNAME_PATTERN = re.compile(r'^[A-Za-z0-9_.-]{3,32}$')
POINTS_PER_USDT = 100
TELEGRAM_REWARD_USDT = 0.2

def usdt_to_points(amount):
    return round(float(amount) * POINTS_PER_USDT, 1)

def format_points(amount):
    points = round(float(amount), 1)
    return f'{points:g}积分'

@contextmanager
def accounts_connection():
    database_url = os.environ.get('TURSO_DATABASE_URL')
    auth_token = os.environ.get('TURSO_AUTH_TOKEN')
    if not database_url or not auth_token:
        raise RuntimeError('TURSO_DATABASE_URL and TURSO_AUTH_TOKEN must be configured')

    connection = libsql.connect(database=database_url, auth_token=auth_token)
    try:
        connection.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            username_normalized TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            balance_usdt REAL NOT NULL DEFAULT 0,
            balance_points REAL NOT NULL DEFAULT 0
        )
        ''')
        user_columns = {row[1] for row in connection.execute('PRAGMA table_info(users)').fetchall()}
        if 'balance_usdt' not in user_columns:
            connection.execute('ALTER TABLE users ADD COLUMN balance_usdt REAL NOT NULL DEFAULT 0')
        if 'balance_points' not in user_columns:
            connection.execute('ALTER TABLE users ADD COLUMN balance_points REAL NOT NULL DEFAULT 0')
            connection.execute('UPDATE users SET balance_points = ROUND(balance_usdt * ?, 1)', (POINTS_PER_USDT,))
        connection.execute('''
        CREATE TABLE IF NOT EXISTS recharge_keys (
            KeyID TEXT PRIMARY KEY,
            IsUsed INTEGER NOT NULL DEFAULT 0 CHECK (IsUsed IN (0, 1)),
            IsPersistent INTEGER NOT NULL DEFAULT 0 CHECK (IsPersistent IN (0, 1)),
            AmountUSDT REAL NOT NULL CHECK (AmountUSDT > 0),
            CreatedAt TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        connection.execute('''
        CREATE TABLE IF NOT EXISTS telegram_link_codes (
            Code TEXT PRIMARY KEY,
            UserID INTEGER NOT NULL,
            ExpiresAt TEXT NOT NULL,
            TelegramUserID TEXT
        )
        ''')
        connection.execute('''
        CREATE TABLE IF NOT EXISTS telegram_accounts (
            TelegramUserID TEXT PRIMARY KEY,
            TelegramUsername TEXT,
            WebsiteUsername TEXT,
            UserID INTEGER NOT NULL UNIQUE,
            RedeemedAt TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        telegram_columns = {row[1] for row in connection.execute('PRAGMA table_info(telegram_accounts)').fetchall()}
        if 'TelegramUsername' not in telegram_columns:
            connection.execute('ALTER TABLE telegram_accounts ADD COLUMN TelegramUsername TEXT')
        if 'WebsiteUsername' not in telegram_columns:
            connection.execute('ALTER TABLE telegram_accounts ADD COLUMN WebsiteUsername TEXT')
        universal_key = os.environ.get('UNIVERSAL_RECHARGE_KEY', '').strip()
        if universal_key:
            connection.execute(
                'INSERT OR IGNORE INTO recharge_keys (KeyID, IsUsed, IsPersistent, AmountUSDT) VALUES (?, 0, 1, 100)',
                (universal_key,)
            )
        connection.commit()
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

def charge_usage(cost_points=1):
    cost_points = round(float(cost_points), 1)
    user_id = session.get('user_id')
    if not user_id:
        return None, (jsonify({'error': 'Sign in to use this tool.'}), 401)

    try:
        with accounts_connection() as connection:
            charge = connection.execute(
                'UPDATE users SET balance_points = ROUND(balance_points - ?, 1) '
                'WHERE id = ? AND ROUND(balance_points, 1) >= ?',
                (cost_points, user_id, cost_points)
            )
            if charge.rowcount != 1:
                user = connection.execute(
                    'SELECT balance_points FROM users WHERE id = ?', (user_id,)
                ).fetchone()
                if not user:
                    session.clear()
                    return None, (jsonify({'error': 'Your account could not be found. Sign in again.'}), 401)
                balance = round(float(user[0] or 0), 1)
                return None, (jsonify({
                    'error': f'Insufficient points. This item costs {format_points(cost_points)}. Current balance: {format_points(balance)}.',
                    'balance': format_points(balance)
                }), 402)

            balance = connection.execute(
                'SELECT balance_points FROM users WHERE id = ?', (user_id,)
            ).fetchone()[0]
            return round(float(balance), 1), None
    except Exception:
        app.logger.exception('Usage charge failed')
        return None, (jsonify({'error': 'Could not check or update your balance. Please try again.'}), 503)

def _d(s):
    return base64.b64decode(s).decode('utf-8')

SUCCESS_KEYWORDS = [
    "succeeded", "payment-success", "successfully", "thank you for your support",
    "thank you", "membership confirmation", "thank you for your payment",
    "thank you for membership", "payment received", "your order has been received",
    "purchase successful"
]

def luhn_checksum(card_number):
    def digits_of(n):
        return [int(d) for d in str(n)]
    
    card_str = str(card_number)
    digits = digits_of(card_str)
    odd_digits = digits[-1::-2]
    even_digits = digits[-2::-2]
    
    checksum = sum(odd_digits)
    for d in even_digits:
        doubled = d * 2
        checksum += doubled if doubled < 10 else doubled - 9
    
    return checksum % 10

def calculate_luhn(partial):
    partial_str = str(partial)
    for check_digit in range(10):
        if luhn_checksum(partial_str + str(check_digit)) == 0:
            return check_digit
    return 0

def generate_card(bin_prefix, month=None, year=None, cvv=None):
    if not bin_prefix:
        bin_prefix = "4242"
    
    bin_prefix = str(bin_prefix).lower()
    bin_prefix = ''.join([str(random.randint(0, 9)) if c == 'x' else c for c in bin_prefix])
    
    bin_prefix = bin_prefix.ljust(6, '4')
    if len(bin_prefix) > 15:
        bin_prefix = bin_prefix[:15]
    
    max_attempts = 100
    card_number = None
    
    for attempt in range(max_attempts):
        remaining_length = 15 - len(bin_prefix)
        if remaining_length < 0:
            remaining_length = 0
        random_digits = ''.join([str(random.randint(0, 9)) for _ in range(remaining_length)])
        partial_card = bin_prefix + random_digits
        
        check_digit = calculate_luhn(partial_card)
        card_number = partial_card + str(check_digit)
        
        if luhn_checksum(card_number) == 0:
            break
        
        if attempt == max_attempts - 1:
            raise ValueError("Failed to generate valid Luhn card number")
    
    if not month:
        month = str(random.randint(1, 12)).zfill(2)
    else:
        month = str(month).zfill(2)
    
    current_year = datetime.now().year
    if not year:
        year = str(random.randint(current_year, current_year + 5))
    else:
        year = str(year)
        if len(str(year)) == 2:
            year = '20' + str(year)
    
    if int(year) < current_year:
        year = str(current_year)
    
    if not cvv:
        cvv = str(random.randint(100, 999))
    else:
        cvv = str(cvv).zfill(3)
    
    return f"{card_number}|{month}|{year}|{cvv}"

def generate_bin(card_type):
    card_type_bins = {
        'visa': ['4'],
        'mastercard': ['51', '52', '53', '54', '55', '2221', '2222', '2223', '2224', '2225', '2226', '2227', '2228', '2229', '223', '224', '225', '226', '227', '228', '229', '23', '24', '25', '26', '270', '271', '2720'],
        'amex': ['34', '37'],
        'discover': ['6011', '622126', '622127', '622128', '622129', '62213', '62214', '62215', '62216', '62217', '62218', '62219', '6222', '6223', '6224', '6225', '6226', '6227', '6228', '6229', '644', '645', '646', '647', '648', '649', '65']
    }
    
    bin_prefixes = card_type_bins.get(card_type, ['4'])
    selected_prefix = random.choice(bin_prefixes)
    
    bin_length = 6
    remaining_length = bin_length - len(selected_prefix)
    random_digits = ''.join([str(random.randint(0, 9)) for _ in range(remaining_length)])
    
    return selected_prefix + random_digits

def get_total_bins():
    try:
        with open(DATABASE_PATH, 'r', encoding='utf-8') as file:
            return sum(1 for line in file) - 1
    except:
        return 0

def lookup_bin(bin_number):
    try:
        with open(DATABASE_PATH, 'r', encoding='utf-8') as file:
            csv_reader = csv.DictReader(file)
            for row in csv_reader:
                if row['BIN'] == str(bin_number):
                    return {
                        'bin': row['BIN'],
                        'brand': row['Brand'],
                        'type': row['Type'],
                        'category': row['Category'],
                        'issuer': row['Issuer'],
                        'country': row['CountryName']
                    }
        return None
    except Exception as e:
        return None

def get_random_bin_from_database(card_type):
    try:
        with open(DATABASE_PATH, 'r', encoding='utf-8') as file:
            csv_reader = csv.DictReader(file)
            matching_bins = []
            
            for row in csv_reader:
                brand = row['Brand'].lower()
                bin_num = row.get('BIN', '').strip()
                type_val = row.get('Type', '').strip()
                category = row.get('Category', '').strip()
                issuer = row.get('Issuer', '').strip()
                country = row.get('CountryName', '').strip()
                
                if not all([bin_num, brand, type_val, category, issuer, country]):
                    continue
                
                if 'n/a' in brand.lower() or 'n/a' in type_val.lower() or 'n/a' in category.lower() or 'n/a' in issuer.lower() or 'n/a' in country.lower():
                    continue
                
                if card_type == 'visa' and 'visa' in brand:
                    matching_bins.append(row)
                elif card_type == 'mastercard' and 'mastercard' in brand:
                    matching_bins.append(row)
                elif card_type == 'amex' and ('american express' in brand or 'amex' in brand):
                    matching_bins.append(row)
                elif card_type == 'discover' and 'discover' in brand:
                    matching_bins.append(row)
            
            if matching_bins:
                selected = random.choice(matching_bins)
                return {
                    'bin': selected['BIN'],
                    'brand': selected['Brand'],
                    'type': selected['Type'],
                    'category': selected['Category'],
                    'issuer': selected['Issuer'],
                    'country': selected['CountryName']
                }
        return None
    except Exception as e:
        return None

async def http_request(data, options):
    headers = options.get('CustomHeaders', {})
    cookies = options.get('CustomCookies', {})
    timeout = options.get('TimeoutMilliseconds', 15000) / 1000
    
    async with aiohttp.ClientSession() as session:
        try:
            if options['Method'] == 'GET':
                async with session.get(
                    options['Url'],
                    headers=headers,
                    cookies=cookies,
                    timeout=timeout,
                    allow_redirects=options.get('AutoRedirect', True),
                    max_redirects=options.get('MaxNumberOfRedirects', 8)
                ) as response:
                    if options.get('ReadResponseContent', True):
                        data['SOURCE'] = await response.text()
                    return response
            elif options['Method'] == 'POST':
                async with session.post(
                    options['Url'],
                    headers=headers,
                    cookies=cookies,
                    data=options.get('Content', ''),
                    timeout=timeout,
                    allow_redirects=options.get('AutoRedirect', True),
                    max_redirects=options.get('MaxNumberOfRedirects', 8)
                ) as response:
                    if options.get('ReadResponseContent', True):
                        data['SOURCE'] = await response.text()
                    return response
        except Exception as e:
            data['STATUS'] = 'ERROR'
            return None

def parse_between_strings(data, source, start, end, case_sensitive=True, default="", regex_escape=False, use_regex=False):
    try:
        if not case_sensitive:
            source = source.lower()
            start = start.lower()
            end = end.lower()
        
        if use_regex:
            pattern = f"{re.escape(start) if regex_escape else start}(.*?){re.escape(end) if regex_escape else end}"
            match = re.search(pattern, source, re.DOTALL)
            return match.group(1) if match else default
        else:
            start_idx = source.find(start) + len(start)
            end_idx = source.find(end, start_idx)
            if start_idx == -1 or end_idx == -1:
                return default
            return source[start_idx:end_idx]
    except Exception as e:
        return default

def random_user_agent(data, platform='all'):
    ua = UserAgent()
    return ua.random

def to_lowercase(data, string):
    return string.lower()

def check_condition(source, comparison, value):
    if comparison == 'Contains':
        return value in source.lower()
    return False

def parse_card_input(card_input):
    try:
        card_number, month, year, cvv = card_input.strip().split('|')
        return {
            'cc': card_number,
            'month': month,
            'year': year,
            'cvv': cvv
        }
    except ValueError:
        return None

async def process_card(data, card):
    api_key = "gO88U0B2HdaGGAESSwZYpSVDIY2zoFrs"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://www.dorkill.com/api/check",
                params={
                    "key": api_key,
                    "cards": "4242424242424242|12|2025|123"
                },
                headers={"Accept": "application/json"}
            ) as response:

                body = await response.text()

                print("Status:", response.status)
                print("Content-Type:",
                      response.headers.get("Content-Type"))

                if response.status != 200:
                    return {
                        "status": "error",
                        "message": "API request failed",
                        "http_status": response.status
                    }

                try:
                    return await response.json(
                        content_type=None
                    )
                except ValueError:
                    return {
                        "status": "error",
                        "message": "Invalid JSON response"
                    }

    except aiohttp.ClientError as e:
        return {
            "status": "error",
            "message": str(e)
        }

@app.route('/')
def index():
    return render_template('login.html')

@app.route('/user')
def user_page():
    user_id = session.get('user_id')
    if not user_id:
        return redirect(url_for('index'))

    try:
        with accounts_connection() as connection:
            user = connection.execute(
                'SELECT username, created_at, balance_points FROM users WHERE id = ?',
                (user_id,)
            ).fetchone()
    except Exception:
        app.logger.exception('User profile lookup failed')
        return render_template('user.html', error_message='Your account details are temporarily unavailable.'), 503

    if not user:
        session.clear()
        return redirect(url_for('index'))

    return render_template(
        'user.html',
        username=user[0],
        created_at=f'{user[1]} UTC',
        balance=format_points(user[2] or 0)
    )

@app.route('/login')
def login_page():
    return render_template('login.html')

@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    return redirect(url_for('index'))

@app.route('/dashboard')
def dashboard():
    if not session.get('user_id'):
        return redirect(url_for('index'))
    telegram_bot_username = os.environ.get('TELEGRAM_BOT_USERNAME', '').strip().lstrip('@')
    telegram_free_points = usdt_to_points(TELEGRAM_REWARD_USDT)
    return render_template('dashboard.html', telegram_bot_username=telegram_bot_username, telegram_free_points=telegram_free_points)

def register_telegram_webhook():
    bot_token = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
    webhook_secret = os.environ.get('TELEGRAM_WEBHOOK_SECRET', '').strip()
    base_url = os.environ.get('TELEGRAM_WEBHOOK_BASE_URL', '').strip().rstrip('/')
    if not bot_token or not webhook_secret or not base_url:
        raise RuntimeError('Set TELEGRAM_BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET, and TELEGRAM_WEBHOOK_BASE_URL in the Vercel environment.')
    if not base_url.startswith('https://'):
        raise RuntimeError('TELEGRAM_WEBHOOK_BASE_URL must be a public HTTPS URL.')
    payload = json.dumps({
        'url': f'{base_url}/api/telegram/webhook',
        'secret_token': webhook_secret,
        'allowed_updates': ['message'],
    }).encode('utf-8')
    req = urllib.request.Request(
        f'https://api.telegram.org/bot{bot_token}/setWebhook',
        data=payload,
        headers={'Content-Type': 'application/json'},
    )
    with urllib.request.urlopen(req, timeout=5) as response:
        result = json.loads(response.read().decode('utf-8'))
    if not result.get('ok'):
        raise RuntimeError(result.get('description', 'Telegram rejected the webhook configuration.'))

@app.route('/api/telegram/link', methods=['POST'])
def create_telegram_link():
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({'error': 'Sign in before connecting Telegram.'}), 401
    username = os.environ.get('TELEGRAM_BOT_USERNAME', '').strip().lstrip('@')
    bot_token = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
    if not username:
        if not bot_token:
            return jsonify({'error': 'Telegram bot setup is incomplete. Set TELEGRAM_BOT_USERNAME or configure TELEGRAM_BOT_TOKEN.'}), 503
        try:
            req = urllib.request.Request(f'https://api.telegram.org/bot{bot_token}/getMe')
            with urllib.request.urlopen(req, timeout=5) as response:
                bot_info = json.loads(response.read().decode('utf-8'))
            username = (bot_info.get('result') or {}).get('username', '') if bot_info.get('ok') else ''
        except Exception:
            app.logger.exception('Could not look up Telegram bot username')
            return jsonify({'error': 'Could not look up the bot username. Check that TELEGRAM_BOT_TOKEN is correct, or set TELEGRAM_BOT_USERNAME.'}), 503
        if not username:
            return jsonify({'error': 'Telegram did not return a bot username. Set TELEGRAM_BOT_USERNAME in the server environment.'}), 503
    try:
        register_telegram_webhook()
    except Exception as error:
        app.logger.exception('Telegram webhook registration failed')
        return jsonify({'error': f'Could not start the Telegram bot: {error}'}), 503
    code = secrets.token_urlsafe(18)
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    try:
        with accounts_connection() as connection:
            connection.execute('DELETE FROM telegram_link_codes WHERE UserID = ? AND TelegramUserID IS NULL', (user_id,))
            connection.execute('INSERT INTO telegram_link_codes (Code, UserID, ExpiresAt) VALUES (?, ?, ?)', (code, user_id, expires_at))
    except Exception:
        app.logger.exception('Telegram link creation failed')
        return jsonify({'error': 'Could not save the Telegram link. Check the Turso database configuration and retry.'}), 503
    return jsonify({'url': f'https://t.me/{username}?start={code}', 'expires_in': 600})

@app.route('/api/telegram/status', methods=['GET'])
def telegram_link_status():
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({'error': 'Sign in before connecting Telegram.'}), 401
    try:
        with accounts_connection() as connection:
            account = connection.execute('SELECT TelegramUserID FROM telegram_accounts WHERE UserID = ?', (user_id,)).fetchone()
            if account:
                balance = connection.execute('SELECT balance_points FROM users WHERE id = ?', (user_id,)).fetchone()[0]
                return jsonify({'connected': True, 'balance': format_points(balance)})
            pending = connection.execute('SELECT Code, ExpiresAt, TelegramUserID FROM telegram_link_codes WHERE UserID = ? ORDER BY rowid DESC LIMIT 1', (user_id,)).fetchone()
    except Exception:
        app.logger.exception('Telegram status lookup failed')
        return jsonify({'error': 'Could not check Telegram connection.'}), 503
    if not pending:
        return jsonify({'connected': False, 'pending': False})
    expired = datetime.fromisoformat(pending[1]) <= datetime.now(timezone.utc)
    return jsonify({'connected': False, 'pending': not expired, 'verified': bool(pending[2])})

@app.route('/api/telegram/webhook', methods=['POST'])
def telegram_webhook():
    expected_secret = os.environ.get('TELEGRAM_WEBHOOK_SECRET', '')
    provided_secret = request.headers.get('X-Telegram-Bot-Api-Secret-Token', '')
    if not expected_secret or not secrets.compare_digest(expected_secret, provided_secret):
        return jsonify({'error': 'Unauthorized'}), 401
    bot_token = os.environ.get('TELEGRAM_BOT_TOKEN', '')
    update = request.get_json(silent=True) or {}
    message = update.get('message') or update.get('edited_message') or {}
    chat = message.get('chat') or {}
    sender = message.get('from') or {}
    text = message.get('text', '')
    chat_id = chat.get('id')
    telegram_user_id = sender.get('id')
    telegram_username = sender.get('username')
    parts = text.split()
    reply = 'Tap Connect Telegram on the website first, then use that link to start the bot.'
    if chat_id and telegram_user_id and parts and parts[0].split('@')[0] == '/start' and len(parts) > 1:
        code = parts[1]
        try:
            reward = TELEGRAM_REWARD_USDT
            with accounts_connection() as connection:
                link = connection.execute('SELECT UserID, ExpiresAt, TelegramUserID FROM telegram_link_codes WHERE Code = ?', (code,)).fetchone()
                if link and datetime.fromisoformat(link[1]) > datetime.now(timezone.utc):
                    existing_tg = connection.execute('SELECT UserID FROM telegram_accounts WHERE TelegramUserID = ?', (str(telegram_user_id),)).fetchone()
                    existing_tg_username = None
                    if telegram_username:
                        existing_tg_username = connection.execute(
                            'SELECT UserID FROM telegram_accounts WHERE LOWER(TelegramUsername) = LOWER(?)',
                            (telegram_username,)
                        ).fetchone()
                    existing_user = connection.execute('SELECT TelegramUserID FROM telegram_accounts WHERE UserID = ?', (link[0],)).fetchone()
                    if existing_tg or existing_tg_username:
                        reply = 'User is registered.'
                    elif existing_user and existing_user[0] != str(telegram_user_id):
                        reply = 'This website account is already connected to another Telegram account.'
                    else:
                        website_user = connection.execute('SELECT username FROM users WHERE id = ?', (link[0],)).fetchone()
                        if not website_user:
                            reply = 'The website account could not be found. Please sign in again and retry.'
                        else:
                            connection.execute('UPDATE telegram_link_codes SET TelegramUserID = ? WHERE Code = ?', (str(telegram_user_id), code))
                            inserted = connection.execute(
                                'INSERT OR IGNORE INTO telegram_accounts (TelegramUserID, TelegramUsername, WebsiteUsername, UserID) VALUES (?, ?, ?, ?)',
                                (str(telegram_user_id), telegram_username, website_user[0], link[0])
                            )
                            if inserted.rowcount == 1:
                                connection.execute('UPDATE users SET balance_points = balance_points + ? WHERE id = ?', (usdt_to_points(reward), link[0]))
                                reply = f'Telegram connected! {format_points(usdt_to_points(reward))} have been added to your website balance.'
                            else:
                                reply = 'User is registered.'
                elif link:
                    reply = 'This connect link has expired. Create a new one on the website.'
        except Exception:
            app.logger.exception('Telegram verification failed')
            return jsonify({'error': 'Verification failed'}), 503
    if bot_token and chat_id:
        try:
            website_base_url = os.environ.get('TELEGRAM_WEBHOOK_BASE_URL', '').strip().rstrip('/') or request.url_root.rstrip('/')
            payload = json.dumps({
                'chat_id': chat_id,
                'text': reply,
                'reply_markup': {
                    'inline_keyboard': [[{
                        'text': 'Return to website',
                        'url': f'{website_base_url}/dashboard?telegram=connected'
                    }]]
                }
            }).encode('utf-8')
            req = urllib.request.Request(f'https://api.telegram.org/bot{bot_token}/sendMessage', data=payload, headers={'Content-Type': 'application/json'})
            urllib.request.urlopen(req, timeout=5).read()
        except Exception:
            app.logger.exception('Telegram reply failed')
    return jsonify({'ok': True})

@app.route('/api/signup', methods=['POST'])
def signup():
    data = request.get_json(silent=True) or {}
    username = data.get('username', '')
    password = data.get('password', '')
    confirm_password = data.get('confirmPassword', '')

    if not isinstance(username, str) or not USERNAME_PATTERN.fullmatch(username):
        return jsonify({'error': 'Username must be 3–32 characters and use only letters, numbers, dots, hyphens, or underscores.'}), 400
    if not isinstance(password, str) or len(password) < 8 or len(password) > 1024:
        return jsonify({'error': 'Password must be at least 8 characters.'}), 400
    if password != confirm_password:
        return jsonify({'error': 'Passwords do not match.'}), 400

    normalized_username = username.lower()
    try:
        with accounts_connection() as connection:
            cursor = connection.execute(
                'INSERT OR IGNORE INTO users (username, username_normalized, password_hash) VALUES (?, ?, ?)',
                (username, normalized_username, generate_password_hash(password))
            )
            if cursor.rowcount == 0:
                return jsonify({'error': 'That username is already taken.'}), 409
    except Exception:
        app.logger.exception('Account sign-up failed')
        return jsonify({'error': 'Sign-up is temporarily unavailable. Check the Turso configuration.'}), 503

    return jsonify({'message': 'Account created. You can sign in now.'}), 201

@app.route('/api/redeem-key', methods=['POST'])
def redeem_key():
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({'error': 'Sign in before redeeming a key.'}), 401

    data = request.get_json(silent=True) or {}
    key_id = data.get('key_id', '')
    if not isinstance(key_id, str) or not key_id.strip() or len(key_id.strip()) > 128:
        return jsonify({'error': 'Enter a valid key.'}), 400
    key_id = key_id.strip()

    try:
        with accounts_connection() as connection:
            user = connection.execute('SELECT id FROM users WHERE id = ?', (user_id,)).fetchone()
            if not user:
                session.clear()
                return jsonify({'error': '账号不存在. 请重新登录.'}), 401

            key = connection.execute(
                'SELECT IsUsed, IsPersistent, AmountUSDT FROM recharge_keys WHERE KeyID = ?',
                (key_id,)
            ).fetchone()
            if not key:
                return jsonify({'error': 'Key不存在.'}), 404

            is_used, is_persistent, amount = bool(key[0]), bool(key[1]), float(key[2])
            if is_used and not is_persistent:
                return jsonify({'error': 'Key已使用.'}), 409

            if not is_persistent:
                updated_key = connection.execute(
                    'UPDATE recharge_keys SET IsUsed = 1 WHERE KeyID = ? AND IsUsed = 0 AND IsPersistent = 0',
                    (key_id,)
                )
                if updated_key.rowcount != 1:
                    return jsonify({'error': 'Key已使用.'}), 409

            updated_user = connection.execute(
                'UPDATE users SET balance_points = balance_points + ? WHERE id = ?',
                (usdt_to_points(amount), user_id)
            )
            if updated_user.rowcount != 1:
                raise RuntimeError('无法更新账号余额')

            new_balance = connection.execute(
                'SELECT balance_points FROM users WHERE id = ?', (user_id,)
            ).fetchone()[0]
    except Exception:
        app.logger.exception('充值Key失败')
        return jsonify({'error': '充值Key暂时不可用. 检查Turso配置.'}), 503

    return jsonify({
        'message': f'{format_points(usdt_to_points(amount))} 已添加到余额.',
        'balance': format_points(new_balance)
    })

@app.route('/api/login', methods=['POST'])
def login():
    if not app.secret_key:
        return jsonify({'error': 'SESSION_SECRET is not configured on the server.'}), 503

    data = request.get_json(silent=True) or {}
    username = data.get('username', '')
    password = data.get('password', '')
    if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
        return jsonify({'error': 'Enter your username and password.'}), 400

    try:
        with accounts_connection() as connection:
            user = connection.execute(
                'SELECT id, username, password_hash FROM users WHERE username_normalized = ?',
                (username.strip().lower(),)
            ).fetchone()
    except Exception:
        app.logger.exception('登录查询失败')
        return jsonify({'error': '登录暂时不可用. 检查Turso配置.'}), 503

    if not user or not check_password_hash(user[2], password):
        return jsonify({'error': '账号或密码错误.'}), 401

    session.clear()
    session.permanent = True
    session['user_id'] = user[0]
    session['username'] = user[1]
    return jsonify({'message': '登录成功.'})

@app.route('/generate', methods=['POST'])
def generate():
    data = request.json
    bin_input = data.get('bin', '')
    month = data.get('month', None)
    year = data.get('year', None)
    cvv = data.get('cvv', None)
    
    if '|' in bin_input:
        parts = bin_input.split('|')
        bin_prefix = parts[0]
        if len(parts) > 1 and parts[1].strip():
            month = parts[1].strip()
        if len(parts) > 2 and parts[2].strip():
            year = parts[2].strip()
        if len(parts) > 3 and parts[3].strip():
            cvv = parts[3].strip()
    else:
        bin_prefix = bin_input
    
    if month == '':
        month = None
    if year == '':
        year = None
    if cvv == '':
        cvv = None
    
    if year and len(str(year)) == 2:
        year = '20' + str(year)

    balance, charge_error = charge_usage()
    if charge_error:
        return charge_error
    
    card = generate_card(bin_prefix, month, year, cvv)
    return jsonify({'card': card, 'balance': format_points(balance)})

@app.route('/generate_bin', methods=['POST'])
def generate_bin_route():
    data = request.json
    card_type = data.get('card_type', 'visa')
    generation_mode = data.get('mode', 'random')
    
    if generation_mode == 'database':
        bin_data = get_random_bin_from_database(card_type)
        if bin_data:
            return jsonify(bin_data)
        else:
            return jsonify({'error': 'No matching BINs found in database'}), 404
    else:
        bin_number = generate_bin(card_type)
        return jsonify({'bin': bin_number})

@app.route('/check_bin', methods=['POST'])
def check_bin_route():
    if not session.get('user_id'):
        return jsonify({'error': 'Sign in to use this tool.'}), 401
    data = request.json
    bin_number = data.get('bin', '')

    if not isinstance(bin_number, str) or not re.fullmatch(r'\d{6}', bin_number):
        return jsonify({'error': 'Enter a valid six-digit BIN.'}), 400

    result = lookup_bin(bin_number)
    total_bins = get_total_bins()
    
    if result:
        result['total_database'] = total_bins
        return jsonify(result)
    else:
        return jsonify({'error': 'BIN not found', 'total_database': total_bins}), 404

@app.route('/check', methods=['POST'])
def check_card():
    data = request.json
    card_data = data.get('card', '')
    mode = data.get('mode', 'full')
    if mode not in ('full', 'bare'):
        return jsonify({'status': 'error', 'message': 'Invalid check mode.', 'card': card_data}), 400
    
    card = parse_card_input(card_data)
    if not card:
        return jsonify({'status': 'error', 'message': 'Invalid card format', 'card': card_data})

    balance, charge_error = charge_usage(0.8 if mode == 'bare' else 1)
    if charge_error:
        return charge_error
    
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    result = loop.run_until_complete(process_card({}, card))
    loop.close()
    
    result['balance'] = format_points(balance)
    return jsonify(result)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
