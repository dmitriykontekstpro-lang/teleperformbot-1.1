"""Скрипт для авторизации в Telegram."""
import asyncio
from src.telegram.telegram_sync import TelegramSync
from src.config.config_manager import config

async def auth():
    config.load('config.example.json')
    sync = TelegramSync(config.telegram_api_id, config.telegram_api_hash)
    
    try:
        await sync.connect()
        
        if sync.is_authorized:
            print("✅ Уже авторизован!")
            me = await sync.get_me()
            print(f"Пользователь: {me.first_name} (@{me.username})")
        else:
            print("⚠️ Требуется авторизация")
            phone = input("Введите номер телефона (+7...): ")
            
            phone_code_hash = await sync.send_code_request(phone, force_sms=True)
            print("📱 Код отправлен в Telegram (SMS fallback)!")
            
            code = input("Введите код из Telegram: ")
            
            try:
                await sync.sign_in(phone, code, phone_code_hash)
                print("✅ Авторизация успешна!")
            except Exception as e:
                if "password" in str(e).lower():
                    password = input("Введите пароль 2FA: ")
                    await sync.sign_in_with_password(password)
                    print("✅ Авторизация с 2FA успешна!")
                else:
                    raise
        
        await sync.disconnect()
        
    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(auth())
