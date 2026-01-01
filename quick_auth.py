"""Quick script to test sending the Telegram login code.
It uses the same API credentials as the main app.
Run: `python quick_auth.py`
"""
import asyncio
from telethon import TelegramClient
from src.config.config_manager import config
from src.utils.logger import get_logger

logger = get_logger(__name__)

async def main():
    config.load('config.example.json')
    client = TelegramClient('quick_auth_session', config.telegram_api_id, config.telegram_api_hash)
    await client.connect()
    try:
        logger.info('Sending code request (force_sms=True)')
        result = await client.send_code_request('+77022699663', force_sms=True)
        print('phone_code_hash:', result.phone_code_hash)
        print('You should receive an SMS with a code now.')
    except Exception as e:
        logger.error(f'Error sending code request: {e}')
        raise
    finally:
        await client.disconnect()

if __name__ == '__main__':
    asyncio.run(main())
