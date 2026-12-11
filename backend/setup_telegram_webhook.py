"""Register the Telegram bot webhook for this app."""
import json
import os
import urllib.request

from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(PROJECT_ROOT, '.env'))

token = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
secret = os.environ.get('TELEGRAM_WEBHOOK_SECRET', '').strip()
base_url = os.environ.get('TELEGRAM_WEBHOOK_BASE_URL', '').strip().rstrip('/')

if not token or not secret or not base_url:
    raise SystemExit('Set TELEGRAM_BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET, and TELEGRAM_WEBHOOK_BASE_URL first.')

payload = json.dumps({
    'url': f'{base_url}/api/telegram/webhook',
    'secret_token': secret,
    'allowed_updates': ['message'],
}).encode('utf-8')
request = urllib.request.Request(
    f'https://api.telegram.org/bot{token}/setWebhook',
    data=payload,
    headers={'Content-Type': 'application/json'},
)
with urllib.request.urlopen(request, timeout=15) as response:
    result = json.loads(response.read().decode('utf-8'))
if not result.get('ok'):
    raise SystemExit(f"Telegram rejected webhook setup: {result.get('description', 'unknown error')}")
print('Telegram webhook registered successfully.')
