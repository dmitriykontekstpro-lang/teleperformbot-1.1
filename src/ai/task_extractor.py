"""
Модуль извлечения задач из сообщений.

Обертка над OpenAI классификатором для упрощения работы с задачами.
"""

from typing import List, Optional
from datetime import datetime

from ..utils.logger import get_logger
from ..database.models import TelegramMessage, ExtractedTask, TaskPriority, TaskStatus
from ..database.supabase_client import SupabaseClient
from .openai_classifier import OpenAIClassifier
from ..utils.validators import DateValidator

logger = get_logger(__name__)


class TaskExtractor:
    """Извлекатель задач из сообщений."""
    
    def __init__(
        self,
        classifier: OpenAIClassifier,
        supabase_client: Optional[SupabaseClient] = None,
        confidence_threshold: float = 0.7
    ):
        """
        Инициализирует извлекатель задач.
        
        Args:
            classifier: OpenAI классификатор
            supabase_client: Клиент Supabase для сохранения
            confidence_threshold: Минимальная уверенность для сохранения задачи
        """
        self.classifier = classifier
        self.supabase_client = supabase_client
        self.confidence_threshold = confidence_threshold
        
        logger.info(f"TaskExtractor initialized with threshold {confidence_threshold}")
    
    def extract_task(
        self,
        message: TelegramMessage,
        save_to_db: bool = True
    ) -> Optional[ExtractedTask]:
        """
        Извлекает задачу из сообщения.
        
        Args:
            message: Telegram сообщение
            save_to_db: Сохранять ли в БД
            
        Returns:
            Optional[ExtractedTask]: Извлеченная задача или None
        """
        logger.info(f"Extracting task from message {message.id}")
        
        # Используем классификатор для извлечения задачи
        task_data = self.classifier.extract_task(message)
        
        if not task_data:
            logger.debug("No task found in message")
            return None
        
        # Проверяем уверенность
        confidence = task_data.get('confidence', 0.0)
        if confidence < self.confidence_threshold:
            logger.debug(f"Task confidence {confidence} below threshold {self.confidence_threshold}")
            return None
        
        # Парсим дедлайн
        deadline = None
        deadline_str = task_data.get('deadline')
        if deadline_str:
            try:
                deadline = DateValidator.parse(deadline_str)
                logger.debug(f"Parsed deadline: {deadline}")
            except Exception as e:
                logger.warning(f"Failed to parse deadline '{deadline_str}': {e}")
        
        # Преобразуем приоритет
        priority_str = task_data.get('priority', 'средний')
        priority = self._parse_priority(priority_str)
        
        # Создаем модель задачи
        task = ExtractedTask(
            message_id=message.id,
            task_text=task_data.get('task_text', ''),
            priority=priority,
            deadline=deadline,
            status=TaskStatus.NEW,
            confidence=confidence,
            metadata={
                'assigned_to': task_data.get('assigned_to'),
                'extracted_at': datetime.utcnow().isoformat()
            }
        )
        
        # Сохраняем в БД
        if save_to_db and self.supabase_client:
            try:
                saved_task = self.supabase_client.insert_task(task)
                logger.info(f"Task saved with ID {saved_task.id}")
                return saved_task
            except Exception as e:
                logger.error(f"Failed to save task: {e}")
                return task
        
        return task
    
    def extract_tasks_batch(
        self,
        messages: List[TelegramMessage],
        save_to_db: bool = True
    ) -> List[ExtractedTask]:
        """
        Извлекает задачи из нескольких сообщений.
        
        Args:
            messages: Список сообщений
            save_to_db: Сохранять ли в БД
            
        Returns:
            List[ExtractedTask]: Список извлеченных задач
        """
        logger.info(f"Extracting tasks from {len(messages)} messages")
        
        tasks = []
        
        for message in messages:
            try:
                task = self.extract_task(message, save_to_db=save_to_db)
                if task:
                    tasks.append(task)
            except Exception as e:
                logger.error(f"Failed to extract task from message {message.id}: {e}")
        
        logger.info(f"Extracted {len(tasks)} tasks")
        return tasks
    
    @staticmethod
    def _parse_priority(priority_str: str) -> TaskPriority:
        """
        Преобразует строку приоритета в enum.
        
        Args:
            priority_str: Строка с приоритетом
            
        Returns:
            TaskPriority: Enum приоритета
        """
        priority_map = {
            'низкий': TaskPriority.LOW,
            'средний': TaskPriority.MEDIUM,
            'высокий': TaskPriority.HIGH,
            'критический': TaskPriority.CRITICAL,
            'low': TaskPriority.LOW,
            'medium': TaskPriority.MEDIUM,
            'high': TaskPriority.HIGH,
            'critical': TaskPriority.CRITICAL
        }
        
        return priority_map.get(priority_str.lower(), TaskPriority.MEDIUM)
