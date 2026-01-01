"""
Модуль синхронизации сообщений из Telegram.

Использует Telethon для получения сообщений из указанного чата
и сохранения их в Supabase.
"""

import asyncio
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
import io

from telethon import TelegramClient
from telethon.tl.types import Message, User, Channel
from telethon.errors import (
    SessionPasswordNeededError,
    PhoneCodeInvalidError,
    PhoneNumberInvalidError,
    FloodWaitError
)

from ..utils.logger import get_logger
from ..utils.exceptions import (
    TelegramAuthenticationError,
    TelegramAPIError,
    ChatNotFoundError,
    MessageFetchError
)
from ..database.supabase_client import SupabaseClient
from ..database.models import TelegramMessage, SyncStatistics, SenderRole
from .content_analyzer import ContentAnalyzer

logger = get_logger(__name__)


class TelegramSync:
    """Синхронизатор сообщений из Telegram."""
    
    def __init__(
        self,
        api_id: int,
        api_hash: str,
        session_name: str = "telegram_classifier",
        supabase_client: Optional[SupabaseClient] = None
    ):
        """
        Инициализирует синхронизатор Telegram.
        
        Args:
            api_id: Telegram API ID
            api_hash: Telegram API Hash
            session_name: Имя файла сессии
            supabase_client: Клиент Supabase для сохранения
        """
        self.api_id = api_id
        self.api_hash = api_hash
        
        # Настройка пути к сессии (в AppData)
        import os
        if not os.path.isabs(session_name):
            app_data = os.getenv('APPDATA')
            if app_data:
                data_dir = os.path.join(app_data, 'TelePerformbot', 'data')
            else:
                data_dir = os.path.join(os.path.expanduser("~"), '.teleperformbot', 'data')
                
            os.makedirs(data_dir, exist_ok=True)
            self.session_name = os.path.join(data_dir, session_name)
        else:
            self.session_name = session_name

        self.supabase_client = supabase_client
        
        self.client: Optional[TelegramClient] = None
        self._is_authorized = False
        
        logger.info(f"TelegramSync initialized with session: {self.session_name}")
    
    async def connect(self) -> None:
        """Подключается к Telegram."""
        try:
            self.client = TelegramClient(self.session_name, self.api_id, self.api_hash)
            await self.client.connect()
            
            self._is_authorized = await self.client.is_user_authorized()
            
            if self._is_authorized:
                logger.info("Successfully connected to Telegram (already authorized)")
            else:
                logger.info("Connected to Telegram, authorization required")
                
        except Exception as e:
            logger.error(f"Failed to connect to Telegram: {e}")
            raise TelegramAPIError(message=str(e))
    
    async def disconnect(self) -> None:
        """Отключается от Telegram."""
        if self.client:
            await self.client.disconnect()
            logger.info("Disconnected from Telegram")
    
    @property
    def is_authorized(self) -> bool:
        """Проверяет, авторизован ли пользователь."""
        return self._is_authorized
    
    async def send_code_request(self, phone: str, force_sms: bool = False) -> str:
        """
        Отправляет запрос кода подтверждения.
        
        Args:
            phone: Номер телефона
            force_sms: Если True, принудительно отправить код через SMS.
            
        Returns:
            str: phone_code_hash для последующей авторизации
            
        Raises:
            TelegramAuthenticationError: Если не удалось отправить код
        """
        if not self.client:
            raise TelegramAuthenticationError("Client not connected")
        
        try:
            logger.info(f"Sending code request to {phone} (force_sms={force_sms})")
            result = await self.client.send_code_request(phone, force_sms=force_sms)
            logger.info("Code request sent successfully")
            return result.phone_code_hash
            
        except PhoneNumberInvalidError:
            logger.error("Invalid phone number")
            raise TelegramAuthenticationError("Invalid phone number format")
        except Exception as e:
            logger.error(f"Failed to send code request: {e}")
            raise TelegramAuthenticationError(str(e))

    async def start_qr_login(self):
        """
        Начинает процедуру входа по QR-коду.
        Returns:
            qr_login: Объект QRLogin для отслеживания статуса и получения URL.
        """
        if not self.client:
            raise TelegramAuthenticationError("Client not connected")
        
        try:
            logger.info("Starting QR login...")
            return await self.client.qr_login()
        except Exception as e:
            logger.error(f"Failed to start QR login: {e}")
            raise TelegramAuthenticationError(str(e))
    
    async def sign_in(self, phone: str, code: str, phone_code_hash: str) -> bool:
        """
        Авторизуется с кодом подтверждения.
        
        Args:
            phone: Номер телефона
            code: Код подтверждения
            phone_code_hash: Hash из send_code_request
            
        Returns:
            bool: True если авторизация успешна
            
        Raises:
            TelegramAuthenticationError: Если авторизация не удалась
        """
        if not self.client:
            raise TelegramAuthenticationError("Client not connected")
        
        try:
            logger.info("Attempting to sign in with code")
            await self.client.sign_in(phone, code, phone_code_hash=phone_code_hash)
            
            self._is_authorized = True
            logger.info("Successfully signed in")
            return True
            
        except PhoneCodeInvalidError:
            logger.error("Invalid verification code")
            raise TelegramAuthenticationError("Invalid verification code")
        except SessionPasswordNeededError:
            logger.warning("2FA password required")
            raise TelegramAuthenticationError("2FA password required. Please provide password.")
        except Exception as e:
            logger.error(f"Sign in failed: {e}")
            raise TelegramAuthenticationError(str(e))
    
    async def sign_in_with_password(self, password: str) -> bool:
        """
        Авторизуется с 2FA паролем.
        
        Args:
            password: 2FA пароль
            
        Returns:
            bool: True если авторизация успешна
        """
        if not self.client:
            raise TelegramAuthenticationError("Client not connected")
        
        try:
            logger.info("Attempting to sign in with 2FA password")
            await self.client.sign_in(password=password)
            
            self._is_authorized = True
            logger.info("Successfully signed in with 2FA")
            return True
            
        except Exception as e:
            logger.error(f"2FA sign in failed: {e}")
            raise TelegramAuthenticationError(f"2FA authentication failed: {e}")
    
    async def get_chat_entity(self, chat_identifier: str):
        """
        Получает entity чата по username или ID.
        
        Args:
            chat_identifier: Username чата (без @) или ID
            
        Returns:
            Chat entity
            
        Raises:
            ChatNotFoundError: Если чат не найден
        """
        if not self.client or not self._is_authorized:
            raise TelegramAuthenticationError("Not authorized")
        
        try:
            # Пробуем получить по username
            if not chat_identifier.isdigit():
                chat_identifier = chat_identifier.lstrip('@')
            
            logger.info(f"Fetching chat entity: {chat_identifier}")
            entity = await self.client.get_entity(chat_identifier)
            logger.info(f"Chat found: {entity.title if hasattr(entity, 'title') else entity.username}")
            
            return entity
            
        except ValueError as e:
            logger.error(f"Chat not found: {chat_identifier}")
            raise ChatNotFoundError(chat_identifier)
        except Exception as e:
            logger.error(f"Failed to get chat entity: {e}")
            raise TelegramAPIError(message=str(e))
    
    async def fetch_messages(
        self,
        chat_identifier: str,
        limit: int = 100,
        offset_id: int = 0,
        min_id: int = 0,
        max_id: int = 0
    ) -> List[Message]:
        """
        Получает сообщения из чата.
        
        Args:
            chat_identifier: Username чата или ID
            limit: Максимальное количество сообщений
            offset_id: ID сообщения для начала выборки
            min_id: Минимальный ID сообщения
            max_id: Максимальный ID сообщения
            
        Returns:
            List[Message]: Список сообщений
        """
        if not self.client or not self._is_authorized:
            raise TelegramAuthenticationError("Not authorized")
        
        try:
            entity = await self.get_chat_entity(chat_identifier)
            
            logger.info(f"Fetching up to {limit} messages from {chat_identifier}")
            
            messages = await self.client.get_messages(
                entity,
                limit=limit,
                offset_id=offset_id,
                min_id=min_id,
                max_id=max_id
            )
            
            logger.info(f"Fetched {len(messages)} messages")
            return messages
            
        except FloodWaitError as e:
            logger.warning(f"Flood wait: need to wait {e.seconds} seconds")
            raise MessageFetchError(f"Rate limited, wait {e.seconds} seconds")
        except Exception as e:
            logger.error(f"Failed to fetch messages: {e}")
            raise MessageFetchError(str(e))
    
    async def sync_messages(
        self,
        chat_identifier: str = "Becauseflatsucks",
        limit: int = 100,
        save_to_db: bool = True
    ) -> SyncStatistics:
        """
        Синхронизирует сообщения из чата в базу данных.
        
        Args:
            chat_identifier: Username чата (по умолчанию Becauseflatsucks)
            limit: Максимальное количество сообщений
            save_to_db: Сохранять ли в БД
            
        Returns:
            SyncStatistics: Статистика синхронизации
        """
        start_time = datetime.now()
        stats = SyncStatistics()
        
        try:
            # Получаем сообщения
            messages = await self.fetch_messages(chat_identifier, limit=limit)
            stats.total_messages = len(messages)
            
            if not save_to_db or not self.supabase_client:
                logger.warning("Skipping database save")
                stats.sync_duration = (datetime.now() - start_time).total_seconds()
                return stats
            
            # Получаем ID существующих сообщений для быстрой фильтрации
            logger.debug("Fetching existing message IDs from DB...")
            existing_ids = self.supabase_client.get_existing_message_ids()
            logger.debug(f"Found {len(existing_ids)} existing messages")

            new_models = []
            
            # Обрабатываем сообщения
            for msg in messages:
                try:
                    if msg.id in existing_ids:
                        if getattr(msg, 'document', None):
                             logger.debug(f"DEBUG: Skipping existing message {msg.id} that contains a document. Delete from DB to re-sync.")
                        continue
                        
                    # Создаем модель сообщения
                    telegram_msg = await self._convert_to_model(msg)
                    new_models.append(telegram_msg)
                    
                except Exception as e:
                    logger.error(f"Failed to process message {msg.id}: {e}")
                    stats.errors += 1

            if new_models:
                logger.info(f"Inserting {len(new_models)} new messages...")
                inserted_count = self.supabase_client.insert_messages_batch(new_models)
                stats.new_messages = inserted_count
            else:
                logger.info("No new messages to insert")
            
            stats.sync_duration = (datetime.now() - start_time).total_seconds()
            stats.last_sync_time = datetime.now()
            
            logger.info(
                f"Sync completed: {stats.new_messages} new, "
                f"{stats.errors} errors, {stats.sync_duration:.2f}s"
            )
            
            return stats
            
        except Exception as e:
            logger.error(f"Sync failed: {e}")
            stats.errors += 1
            stats.sync_duration = (datetime.now() - start_time).total_seconds()
            raise
    
    async def _convert_to_model(self, message: Message) -> TelegramMessage:
        """
        Преобразует Telegram сообщение в модель для БД.
        
        Args:
            message: Telegram сообщение
            
        Returns:
            TelegramMessage: Модель для сохранения
        """
        # Анализируем содержимое
        content_info = ContentAnalyzer.analyze_message(message)
        sender_info = ContentAnalyzer.extract_sender_info(message)
        
        # Обработка медиа (фото или документ)
        # Ограничение на размер файла: 50 МБ (для поддержки большинства рабочих файлов)
        MAX_FILE_SIZE = 50 * 1024 * 1024
        
        is_media = False
        file_size = 0
        mime_type = "application/octet-stream"
        
        if message.photo:
            is_media = True
            # Фото обычно небольшие, но можно проверить, если доступно
        elif message.voice:
            is_media = True
            file_size = getattr(message.document, 'size', 0)
            mime_type = "audio/ogg"
            logger.debug(f"Found voice message {message.id}: size={file_size}")
        elif message.document:
            is_media = True
            file_size = getattr(message.document, 'size', 0)
            mime_type = getattr(message.document, 'mime_type', 'application/octet-stream')
            logger.debug(f"Found document in message {message.id}: mime={mime_type}, size={file_size}")

        if is_media and self.supabase_client:
            try:
                # Проверяем размер для документов
                if message.document and file_size > MAX_FILE_SIZE:
                    logger.warning(f"File too big ({file_size} bytes), skipping download for message {message.id}")
                else:
                    # Проверяем соединение
                    if not self.client.is_connected():
                        logger.warning("Client disconnected during media download, reconnecting...")
                        await self.client.connect()

                    # Скачиваем
                    byte_io = io.BytesIO()
                    await self.client.download_media(message, file=byte_io)
                    byte_io.seek(0)
                    file_data = byte_io.getvalue()
                    
                    # Определяем путь и имя
                    bucket = "telegram_media"
                    path = ""
                    
                    if message.photo:
                        path = f"photos/{message.id}.jpg"
                        mime_type = "image/jpeg"
                    elif message.voice:
                        path = f"voice/{message.id}.ogg"
                        mime_type = "audio/ogg"
                    elif message.document:
                        # Пытаемся получить имя файла
                        original_name = None
                        for attr in getattr(message.document, 'attributes', []):
                            if hasattr(attr, 'file_name'):
                                original_name = attr.file_name
                                break
                        
                        if original_name:
                            # Санитайзинг имени файла (транслитерация кириллицы, удаление спецсимволов)
                            translit = {
                                'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'yo',
                                'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
                                'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
                                'ф': 'f', 'х': 'h', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sch',
                                'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya'
                            }
                            safe_name = original_name.lower()
                            new_name = ""
                            for char in safe_name:
                                if char in translit:
                                    new_name += translit[char]
                                elif char.isalnum() or char in "._-":
                                    new_name += char
                                else:
                                    new_name += "_"
                            
                            # Убираем повторяющиеся подчеркивания
                            while "__" in new_name:
                                new_name = new_name.replace("__", "_")
                                
                            path = f"documents/{message.id}/{new_name}"
                        else:
                            # Пытаемся угадать расширение
                            import mimetypes
                            ext = mimetypes.guess_extension(mime_type) or ".bin"
                            path = f"documents/{message.id}{ext}"
                    
                    # Загружаем
                    public_url = self.supabase_client.upload_file(bucket, path, file_data, content_type=mime_type)
                    
                    if public_url:
                        if not content_info.get('document_metadata'):
                            content_info['document_metadata'] = {}
                        
                        meta = content_info['document_metadata']
                        # Сохраняем url
                        if 'media_urls' not in meta: meta['media_urls'] = []
                        meta['media_urls'].append(public_url)
                        meta['media_url'] = public_url # совместимость
                        
                        # Доп метаданные файла
                        meta['file_name'] = path.split('/')[-1]
                        meta['mime_type'] = mime_type
                        meta['file_size'] = len(file_data)
                        
                        logger.debug(f"Uploaded media for message {message.id}: {public_url}")
                    
            except Exception as e:
                logger.error(f"Failed to process media for message {message.id}: {e}")
                    
            except Exception as e:
                logger.error(f"Failed to process media for message {message.id}: {e}")
        
        # Создаем модель
        telegram_msg = TelegramMessage(
            telegram_message_id=message.id,
            sent_at=message.date.replace(tzinfo=timezone.utc),
            content=message.message or "",
            loaded_at=datetime.now(timezone.utc),
            
            # Отправитель
            sender_id=sender_info['sender_id'],
            sender_username=sender_info['sender_username'],
            sender_first_name=sender_info['sender_first_name'],
            sender_last_name=sender_info['sender_last_name'],
            sender_role=SenderRole.UNKNOWN,  # Будет определено позже
            
            # Пересылка
            is_forwarded=content_info.get('is_forwarded', False),
            forwarded_from_id=(content_info.get('forwarded_data') or {}).get('forwarded_from_id'),
            forwarded_from_name=(content_info.get('forwarded_data') or {}).get('forwarded_from_name'),
            forwarded_date=(content_info.get('forwarded_data') or {}).get('forwarded_date'),
            
            # Тип содержимого
            content_type=content_info['content_type'],
            data_types=ContentAnalyzer.merge_data_types(content_info.get('data_types', [])),
            extracted_urls=content_info.get('extracted_urls', []),
            document_metadata=content_info.get('document_metadata')
        )
        
        return telegram_msg
    
    async def get_me(self) -> Optional[User]:
        """
        Получает информацию о текущем пользователе.
        
        Returns:
            User: Информация о пользователе или None
        """
        if not self.client or not self._is_authorized:
            return None
        
        try:
            me = await self.client.get_me()
            logger.info(f"Current user: {me.first_name} (@{me.username})")
            return me
        except Exception as e:
            logger.error(f"Failed to get user info: {e}")
            return None


# Удобная функция для быстрого использования
async def quick_sync(
    api_id: int,
    api_hash: str,
    phone: str,
    supabase_client: SupabaseClient,
    chat_identifier: str = "Becauseflatsucks",
    limit: int = 100
) -> SyncStatistics:
    """
    Быстрая синхронизация сообщений (для уже авторизованной сессии).
    
    Args:
        api_id: Telegram API ID
        api_hash: Telegram API Hash
        phone: Номер телефона
        supabase_client: Клиент Supabase
        chat_identifier: Чат для синхронизации
        limit: Максимальное количество сообщений
        
    Returns:
        SyncStatistics: Результат синхронизации
    """
    sync = TelegramSync(api_id, api_hash, supabase_client=supabase_client)
    
    try:
        await sync.connect()
        
        if not sync.is_authorized:
            raise TelegramAuthenticationError("Not authorized. Please authorize first.")
        
        stats = await sync.sync_messages(chat_identifier, limit=limit)
        
        return stats
        
    finally:
        await sync.disconnect()
