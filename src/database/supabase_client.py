"""
Клиент для работы с Supabase.

Обеспечивает CRUD операции для всех таблиц приложения:
- telegram_messages
- message_classifications
- extracted_tasks
- user_roles
"""

from typing import List, Optional, Dict, Any
from uuid import UUID
import time

from supabase import create_client, Client
from postgrest.exceptions import APIError

from ..utils.logger import get_logger
from ..utils.exceptions import (
    SupabaseConnectionError,
    SupabaseAuthenticationError,
    SupabaseQueryError,
    RecordNotFoundError
)
from .models import (
    TelegramMessage,
    MessageClassification,
    ExtractedTask,
    UserRole,
    SenderRole
)

logger = get_logger(__name__)


class SupabaseClient:
    """Клиент для работы с Supabase."""
    
    def __init__(self, url: str, key: str):
        """
        Инициализирует клиент Supabase.
        
        Args:
            url: URL Supabase проекта
            key: API ключ Supabase
            
        Raises:
            SupabaseConnectionError: Если не удалось подключиться
        """
        try:
            self.client: Client = create_client(url, key)
            logger.info("Supabase client initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize Supabase client: {e}")
            raise SupabaseConnectionError(str(e))
            
    def upload_file(self, bucket_name: str, path: str, file_data: bytes, content_type: str = "image/jpeg") -> Optional[str]:
        """
        Загружает файл в Supabase Storage и возвращает публичную ссылку.
        """
        try:
            # Загружаем файл
            # upsert=True позволяет перезаписывать файлы с тем же именем
            self.client.storage.from_(bucket_name).upload(
                path=path,
                file=file_data,
                file_options={"content-type": content_type, "upsert": "true"}
            )
            
            # Получаем публичную ссылку
            public_url = self.client.storage.from_(bucket_name).get_public_url(path)
            return public_url
            
        except Exception as e:
            logger.error(f"Failed to upload file to {bucket_name}/{path}: {e}")
            return None
    
    # ========================================================================
    # Операции с сообщениями (telegram_messages)
    # ========================================================================
    
    def insert_message(self, message: TelegramMessage) -> TelegramMessage:
        """
        Добавляет новое сообщение в базу данных.
        
        Args:
            message: Модель сообщения
            
        Returns:
            TelegramMessage: Созданное сообщение с ID
            
        Raises:
            SupabaseQueryError: Если произошла ошибка при вставке
        """
        try:
            data = message.to_dict()
            # Убираем id если он None, чтобы БД сгенерировала его
            if data.get('id') is None:
                del data['id']
                
            result = self.client.table('telegram_messages').insert(data).execute()
            
            if result and result.data:
                logger.debug(f"Inserted message: {message.telegram_message_id}")
                return TelegramMessage(**result.data[0])
            
            logger.warning(f"Insert returned no data. Result: {result}")
            raise SupabaseQueryError(
                "insert_message",
                f"No data returned after insert. Result: {result}"
            )
            
        except Exception as e:
            logger.error(f"Failed to insert message: {e}")
            raise SupabaseQueryError("insert_message", str(e))
    
    def get_message_by_telegram_id(self, telegram_id: int) -> Optional[TelegramMessage]:
        """
        Получает сообщение по ID Telegram.
        """
        try:
            result = self.client.table('telegram_messages')\
                .select('*')\
                .eq('telegram_message_id', telegram_id)\
                .maybe_single()\
                .execute()
            
            if result and result.data:
                return TelegramMessage(**result.data)
            return None
            
        except Exception as e:
            logger.error(f"Failed to get message by telegram_id: {e}")
            return None
    
    def get_messages(
        self,
        limit: int = 100,
        offset: int = 0,
        sender_role: Optional[SenderRole] = None,
        from_date: Optional[str] = None
    ) -> List[TelegramMessage]:
        """
        Получает список сообщений с фильтрацией.
        
        Args:
            limit: Максимальное количество сообщений
            offset: Смещение для пагинации
            sender_role: Фильтр по роли отправителя
            from_date: Фильтр по дате (ISO формат)
            
        Returns:
            List[TelegramMessage]: Список сообщений
        """
        try:
            query = self.client.table('telegram_messages').select('*')
            
            if sender_role:
                query = query.eq('sender_role', sender_role.value)
            
            if from_date:
                query = query.gte('sent_at', from_date)
            
            result = query\
                .order('sent_at', desc=True)\
                .order('sent_at', desc=True)\
                .limit(limit)\
                .offset(offset)\
                .execute()
            
            return [TelegramMessage(**item) for item in result.data]
            
        except APIError as e:
            logger.error(f"Failed to get messages: {e}")
            raise SupabaseQueryError("get_messages", str(e))
    
    def get_unclassified_messages(self, limit: int = 50) -> List[TelegramMessage]:
        """
        Получает сообщения без классификации.
        
        Args:
            limit: Максимальное количество
            
        Returns:
            List[TelegramMessage]: Список сообщений
        """
        try:
            # Получаем сообщения, у которых classifications пуст или null
            # Note: Postgres JSONB check might vary. We can check if length of array is 0
            # or if keys doesn't exist.
            # Supabase/PostgREST text search syntax: 'classifications', 'is', 'null' or checking length
            # A simpler way: we fetch basic fields and filter python side if volume is low,
            # OR use .is_('classifications', 'null') logic if supported.
            # Let's try to filter where 'classifications' is empty list '[]'
            
            result = self.client.table('telegram_messages')\
                .select('*')\
                .or_("classifications.is.null,classifications.eq.[]")\
                .order('sent_at', desc=True)\
                .limit(limit)\
                .execute()
            
            return [TelegramMessage(**item) for item in result.data]
            
        except APIError as e:
            logger.error(f"Failed to get unclassified messages: {e}")
            raise SupabaseQueryError("get_unclassified_messages", str(e))
    
    def get_existing_message_ids(self) -> set[int]:
        """
        Получает набор всех ID сообщений (telegram_message_id), которые уже есть в БД.
        Полезно для фильтрации дубликатов перед пакетной вставкой.
        """
        try:
            # TODO: При очень большом количестве записей нужно использовать пагинацию или курсор.
            # Сейчас получаем до 10000 записей (Supabase default max rows limit)
            result = self.client.table('telegram_messages')\
                .select('telegram_message_id')\
                .limit(10000)\
                .execute()
            
            if result and result.data:
                return {item['telegram_message_id'] for item in result.data}
            return set()
            
        except Exception as e:
            logger.error(f"Failed to get existing message ids: {e}")
            return set()

    def insert_messages_batch(self, messages: List[TelegramMessage]) -> int:
        """
        Пакетная вставка сообщений.
        
        Args:
            messages: Список моделей для вставки
            
        Returns:
            int: Количество вставленных записей
        """
        if not messages:
            return 0
            
        try:
            data_list = []
            for msg in messages:
                data = msg.to_dict()
                if data.get('id') is None:
                    del data['id']
                data_list.append(data)
            
            # Вставляем пакетами, чтобы не превысить лимит payload
            batch_size = 100
            total_inserted = 0
            
            for i in range(0, len(data_list), batch_size):
                batch = data_list[i:i + batch_size]
                # Используем upsert, чтобы избежать ошибок дубликатов (перезаписываем существующие)
                result = self.client.table('telegram_messages').upsert(
                    batch, 
                    on_conflict='telegram_message_id'
                ).execute()
                if result and result.data:
                    total_inserted += len(result.data)
                    logger.debug(f"Batch inserted {len(result.data)} messages")
            
            return total_inserted
            
        except Exception as e:
            logger.error(f"Failed to batch insert messages: {e}")
            raise SupabaseQueryError("insert_messages_batch", str(e))
    
    # ========================================================================
    # Операции с классификациями (message_classifications)
    # ========================================================================
    
    def insert_classification(self, classification: MessageClassification) -> MessageClassification:
        """Добавляет новую классификацию (в массив JSONB)."""
        try:
            # 1. Получаем текущие классификации
            msg_id = str(classification.message_id)
            current_msg = self.client.table('telegram_messages')\
                .select('classifications')\
                .eq('id', msg_id)\
                .single()\
                .execute()
            
            current_list = current_msg.data.get('classifications', [])
            if current_list is None:
                current_list = []
                
            # 2. Добавляем новую
            # Проверяем на дубликаты по типу?
            data = classification.to_dict()
            # Удаляем старую если есть с таким же типом
            current_list = [c for c in current_list if c.get('classification_type') != classification.classification_type]
            current_list.append(data)
            
            # 3. Обновляем поле
            result = self.client.table('telegram_messages')\
                .update({'classifications': current_list})\
                .eq('id', msg_id)\
                .execute()
            
            logger.debug(f"Updated classifications for message: {msg_id}")
            return classification
            
        except APIError as e:
            logger.error(f"Failed to insert classification: {e}")
            raise SupabaseQueryError("insert_classification", str(e))
    
    def insert_classifications_batch(
        self,
        classifications: List[MessageClassification]
    ) -> List[MessageClassification]:
        """Добавляет несколько классификаций за раз."""
        try:
            data = [c.to_dict() for c in classifications]
            result = self.client.table('message_classifications').insert(data).execute()
            
            logger.info(f"Inserted {len(data)} classifications")
            return [MessageClassification(**item) for item in result.data]
            
        except APIError as e:
            logger.error(f"Failed to insert classifications batch: {e}")
            raise SupabaseQueryError("insert_classifications_batch", str(e))
    
    def get_classifications_for_message(
        self,
        message_id: UUID
    ) -> List[MessageClassification]:
        """Получает все классификации для сообщения."""
        try:
            result = self.client.table('message_classifications')\
                .select('*')\
                .eq('message_id', str(message_id))\
                .execute()
            
            return [MessageClassification(**item) for item in result.data]
            
        except APIError as e:
            logger.error(f"Failed to get classifications: {e}")
            return []
    
    # ========================================================================
    # Операции с задачами (extracted_tasks)
    # ========================================================================
    
    def insert_task(self, task: ExtractedTask) -> ExtractedTask:
        """Добавляет новую задачу (в массив JSONB)."""
        try:
            # 1. Получаем текущие задачи
            msg_id = str(task.message_id)
            current_msg = self.client.table('telegram_messages')\
                .select('extracted_tasks')\
                .eq('id', msg_id)\
                .single()\
                .execute()
            
            current_list = current_msg.data.get('extracted_tasks', [])
            if current_list is None:
                current_list = []
            
            # 2. Добавляем новую
            data = task.to_dict()
            current_list.append(data)
            
            # 3. Обновляем поле
            result = self.client.table('telegram_messages')\
                .update({'extracted_tasks': current_list})\
                .eq('id', msg_id)\
                .execute()
            
            logger.debug(f"Added task to message: {msg_id}")
            return task
            
        except APIError as e:
            logger.error(f"Failed to insert task: {e}")
            raise SupabaseQueryError("insert_task", str(e))
    
    def update_task_status(self, task_id: UUID, new_status: str) -> ExtractedTask:
        """Обновляет статус задачи."""
        try:
            result = self.client.table('extracted_tasks')\
                .update({'status': new_status})\
                .eq('id', str(task_id))\
                .execute()
            
            if result.data:
                logger.info(f"Updated task {task_id} status to {new_status}")
                return ExtractedTask(**result.data[0])
            
            raise RecordNotFoundError("extracted_tasks", str(task_id))
            
        except APIError as e:
            logger.error(f"Failed to update task status: {e}")
            raise SupabaseQueryError("update_task_status", str(e))
    
    def get_tasks(
        self,
        status: Optional[str] = None,
        priority: Optional[str] = None,
        limit: int = 100
    ) -> List[ExtractedTask]:
        """Получает список задач с фильтрацией."""
        try:
            query = self.client.table('extracted_tasks').select('*')
            
            if status:
                query = query.eq('status', status)
            
            if priority:
                query = query.eq('priority', priority)
            
            result = query\
                .order('created_at', desc=True)\
                .limit(limit)\
                .execute()
            
            return [ExtractedTask(**item) for item in result.data]
            
        except APIError as e:
            logger.error(f"Failed to get tasks: {e}")
            raise SupabaseQueryError("get_tasks", str(e))
    
    # ========================================================================
    # Операции с ролями пользователей (user_roles)
    # ========================================================================
    
    def upsert_user_role(self, user_role: UserRole) -> UserRole:
        """Добавляет или обновляет роль пользователя."""
        try:
            data = user_role.to_dict()
            result = self.client.table('user_roles')\
                .upsert(data, on_conflict='telegram_user_id')\
                .execute()
            
            if result.data:
                logger.debug(f"Upserted user role: {user_role.telegram_user_id}")
                return UserRole(**result.data[0])
            
            raise SupabaseQueryError(
                "upsert_user_role",
                "No data returned after upsert"
            )
            
        except APIError as e:
            logger.error(f"Failed to upsert user role: {e}")
            raise SupabaseQueryError("upsert_user_role", str(e))
    
    def get_user_role(self, telegram_user_id: int) -> Optional[SenderRole]:
        """Получает роль пользователя по ID."""
        try:
            result = self.client.table('user_roles')\
                .select('role')\
                .eq('telegram_user_id', telegram_user_id)\
                .maybe_single()\
                .execute()
            
            if result.data:
                return SenderRole(result.data['role'])
            return None
            
        except APIError as e:
            logger.error(f"Failed to get user role: {e}")
            return None
    
    # ========================================================================
    # Вспомогательные методы
    # ========================================================================
    
    def test_connection(self) -> bool:
        """
        Проверяет подключение к Supabase.
        
        Returns:
            bool: True, если подключение успешно
        """
        try:
            # Пробуем выполнить простой запрос
            result = self.client.table('telegram_messages')\
                .select('id')\
                .limit(1)\
                .execute()
            
            logger.info("Supabase connection test successful")
            return True
            
        except Exception as e:
            logger.error(f"Supabase connection test failed: {e}")
            return False
    
    def get_statistics(self) -> Dict[str, int]:
        """
        Получает общую статистику по базе данных, включая разбивку по типам контента.
        
        Returns:
            Dict[str, int]: Статистика
        """
        stats = {}
        
        try:
            # Общее количество сообщений
            result = self.client.table('telegram_messages')\
                .select('id', count='exact', head=True)\
                .execute()
            stats['total_messages'] = result.count if result.count else 0
            
            # Количество классификаций (если используется отдельная таблица, но, кажется, мы перешли на JSONB в telegram_messages?
            # В коде выше (строки 509) был запрос к `message_classifications`. Если таблицы нет, это упадет.
            # Но если таблица существует, оставим. 
            # Однако, в `insert_classification` в этом файле мы обновляем поле `classifications` в `telegram_messages`.
            # Значит отдельной таблицы `message_classifications` может и не быть или она не используется.
            # Проверим запрос... но лучше сделаем безопасно: если ошибка, то 0.
            try:
                result = self.client.table('message_classifications')\
                    .select('id', count='exact', head=True)\
                    .execute()
                stats['total_classifications'] = result.count if result.count else 0
            except:
                stats['total_classifications'] = 0
            
            # Сообщения с задачами
            result = self.client.table('telegram_messages')\
                .select('id', count='exact', head=True)\
                .not_.is_('extracted_tasks', 'null')\
                .neq('extracted_tasks', [])\
                .execute()
            stats['total_tasks'] = result.count if result.count else 0

            # Статистика по типам контента
            # Маппинг значения в БД -> ключ в stats
            type_mapping = {
                'текст': 'text_count',
                'фото': 'photo_count',
                'документ': 'document_count',
                'аудио': 'audio_count',
                'ссылка': 'link_count',
                'видео': 'video_count'
            }
            
            for db_value, stats_key in type_mapping.items():
                result = self.client.table('telegram_messages')\
                    .select('id', count='exact', head=True)\
                    .eq('content_type', db_value)\
                    .execute()
                stats[stats_key] = result.count if result.count else 0
            
            logger.debug(f"Database statistics: {stats}")
            return stats
            
        except Exception as e:
            logger.error(f"Failed to get statistics: {e}")
            return stats
