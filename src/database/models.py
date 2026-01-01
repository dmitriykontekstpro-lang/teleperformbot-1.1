"""
Модели данных для Telegram Message Classifier.

Использует Pydantic для валидации и сериализации данных.
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from enum import Enum
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator, ConfigDict


# ============================================================================
# Перечисления (Enums)
# ============================================================================

class SenderRole(str, Enum):
    """Роль отправителя сообщения."""
    WORKER = "работник"
    MANAGER = "руководитель"
    UNKNOWN = "unknown"


class ContentType(str, Enum):
    """Тип содержимого сообщения."""
    TEXT = "текст"
    LINK = "ссылка"
    DOCUMENT = "документ"
    QUOTE = "цитата"
    PHOTO = "фото"
    VIDEO = "видео"
    AUDIO = "аудио"
    STICKER = "стикер"
    OTHER = "другое"


class TaskPriority(str, Enum):
    """Приоритет задачи."""
    LOW = "низкий"
    MEDIUM = "средний"
    HIGH = "высокий"
    CRITICAL = "критический"


class TaskStatus(str, Enum):
    """Статус задачи."""
    NEW = "новая"
    IN_PROGRESS = "в_работе"
    COMPLETED = "выполнена"
    CANCELLED = "отменена"


# ============================================================================
# Модели данных
# ============================================================================

class TelegramMessage(BaseModel):
    """Модель Telegram сообщения."""
    
    model_config = ConfigDict(use_enum_values=True, from_attributes=True)
    
    # Основные поля
    id: Optional[UUID] = Field(default_factory=uuid4, description="UUID записи в БД")
    telegram_message_id: int = Field(..., description="ID сообщения в Telegram", gt=0)
    sent_at: datetime = Field(..., description="Дата и время отправки в Telegram")
    content: Optional[str] = Field(None, description="Содержание сообщения")
    loaded_at: datetime = Field(default_factory=datetime.utcnow, description="Дата загрузки в Supabase")
    
    # Информация об отправителе
    sender_id: int = Field(..., description="ID отправителя в Telegram", gt=0)
    sender_username: Optional[str] = Field(None, description="Username отправителя")
    sender_first_name: Optional[str] = Field(None, description="Имя отправителя")
    sender_last_name: Optional[str] = Field(None, description="Фамилия отправителя")
    sender_role: SenderRole = Field(default=SenderRole.UNKNOWN, description="Роль отправителя")
    
    # Информация о пересылке
    is_forwarded: bool = Field(default=False, description="Переслано ли сообщение")
    forwarded_from_id: Optional[int] = Field(None, description="ID исходного отправителя", gt=0)
    forwarded_from_username: Optional[str] = Field(None, description="Username исходного отправителя")
    forwarded_from_name: Optional[str] = Field(None, description="Имя исходного отправителя")
    forwarded_date: Optional[datetime] = Field(None, description="Дата исходного сообщения")
    
    # Тип содержимого
    content_type: ContentType = Field(default=ContentType.TEXT, description="Тип содержимого")
    data_types: List[str] = Field(default_factory=list, description="Дополнительные типы данных")
    extracted_urls: List[str] = Field(default_factory=list, description="Извлеченные URL")
    document_metadata: Optional[Dict[str, Any]] = Field(None, description="Метаданные документа")
    
    # Поля для хранения всех данных в одной таблице (JSONB)
    classifications: Optional[List[Dict[str, Any]]] = Field(default_factory=list, description="Классификации (JSON)")
    extracted_tasks: Optional[List[Dict[str, Any]]] = Field(default_factory=list, description="Задачи (JSON)")
    
    @field_validator('content')
    @classmethod
    def validate_content(cls, v: Optional[str]) -> Optional[str]:
        """Валидирует содержимое сообщения."""
        if v is not None and len(v) > 4096:
            return v[:4096]  # Ограничиваем максимальную длину
        return v
    
    @property
    def sender_display_name(self) -> str:
        """Возвращает отображаемое имя отправителя."""
        if self.sender_first_name and self.sender_last_name:
            return f"{self.sender_first_name} {self.sender_last_name}"
        elif self.sender_first_name:
            return self.sender_first_name
        elif self.sender_username:
            return f"@{self.sender_username}"
        else:
            return f"User {self.sender_id}"
    
    def to_dict(self) -> Dict[str, Any]:
        """Преобразует модель в словарь для Supabase."""
        data = self.model_dump(mode='json')
        # Преобразуем UUID в строку
        if self.id:
            data['id'] = str(self.id)
        return data


class MessageClassification(BaseModel):
    """Модель классификации сообщения."""
    
    model_config = ConfigDict(use_enum_values=True)
    
    id: Optional[UUID] = Field(default_factory=uuid4, description="UUID записи")
    message_id: UUID = Field(..., description="UUID сообщения")
    classified_at: datetime = Field(default_factory=datetime.utcnow, description="Дата классификации")
    
    classification_type: str = Field(..., description="Тип классификации", min_length=1)
    classification_result: str = Field(..., description="Результат классификации", min_length=1)
    confidence: float = Field(..., description="Уверенность модели", ge=0.0, le=1.0)
    
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Метаданные")
    model_name: Optional[str] = Field(None, description="Имя использованной модели")
    
    def to_dict(self) -> Dict[str, Any]:
        """Преобразует модель в словарь для Supabase."""
        data = self.model_dump(mode='json')
        # Преобразуем UUID в строки
        data['id'] = str(self.id)
        data['message_id'] = str(self.message_id)
        return data


class ExtractedTask(BaseModel):
    """Модель извлеченной задачи."""
    
    model_config = ConfigDict(use_enum_values=True)
    
    id: Optional[UUID] = Field(default_factory=uuid4, description="UUID записи")
    message_id: UUID = Field(..., description="UUID сообщения")
    
    task_text: str = Field(..., description="Текст задачи", min_length=1)
    priority: TaskPriority = Field(default=TaskPriority.MEDIUM, description="Приоритет")
    deadline: Optional[datetime] = Field(None, description="Срок выполнения")
    status: TaskStatus = Field(default=TaskStatus.NEW, description="Статус задачи")
    
    created_at: datetime = Field(default_factory=datetime.utcnow, description="Дата создания")
    updated_at: datetime = Field(default_factory=datetime.utcnow, description="Дата обновления")
    
    confidence: Optional[float] = Field(None, description="Уверенность в извлечении", ge=0.0, le=1.0)
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Метаданные")
    
    @property
    def is_overdue(self) -> bool:
        """Проверяет, просрочена ли задача."""
        if self.deadline is None:
            return False
        return datetime.utcnow() > self.deadline and self.status != TaskStatus.COMPLETED
    
    @property
    def days_until_deadline(self) -> Optional[int]:
        """Возвращает количество дней до дедлайна."""
        if self.deadline is None:
            return None
        delta = self.deadline - datetime.utcnow()
        return delta.days
    
    def to_dict(self) -> Dict[str, Any]:
        """Преобразует модель в словарь для Supabase."""
        data = self.model_dump(mode='json')
        # Преобразуем UUID в строки
        data['id'] = str(self.id)
        data['message_id'] = str(self.message_id)
        return data


class UserRole(BaseModel):
    """Модель роли пользователя."""
    
    model_config = ConfigDict(use_enum_values=True)
    
    id: Optional[UUID] = Field(default_factory=uuid4, description="UUID записи")
    telegram_user_id: int = Field(..., description="ID пользователя в Telegram", gt=0)
    username: Optional[str] = Field(None, description="Username пользователя")
    role: SenderRole = Field(..., description="Роль пользователя")
    
    created_at: datetime = Field(default_factory=datetime.utcnow, description="Дата создания")
    updated_at: datetime = Field(default_factory=datetime.utcnow, description="Дата обновления")
    
    def to_dict(self) -> Dict[str, Any]:
        """Преобразует модель в словарь для Supabase."""
        data = self.model_dump(mode='json')
        data['id'] = str(self.id)
        return data


# ============================================================================
# Вспомогательные модели (для внутреннего использования)
# ============================================================================

class ClassificationRequest(BaseModel):
    """Запрос на классификацию сообщения."""
    
    message_id: UUID = Field(..., description="UUID сообщения")
    message_content: str = Field(..., description="Содержимое сообщения")
    classification_types: List[str] = Field(..., description="Типы классификации")
    sender_role: Optional[SenderRole] = Field(None, description="Роль отправителя")


class ClassificationResponse(BaseModel):
    """Ответ классификации."""
    
    message_id: UUID = Field(..., description="UUID сообщения")
    classifications: List[MessageClassification] = Field(..., description="Результаты классификации")
    extracted_tasks: Optional[List[ExtractedTask]] = Field(None, description="Извлеченные задачи")
    processing_time: float = Field(..., description="Время обработки в секундах")


class SyncStatistics(BaseModel):
    """Статистика синхронизации."""
    
    total_messages: int = Field(default=0, description="Всего сообщений")
    new_messages: int = Field(default=0, description="Новых сообщений")
    updated_messages: int = Field(default=0, description="Обновленных сообщений")
    errors: int = Field(default=0, description="Ошибок")
    sync_duration: float = Field(default=0.0, description="Длительность синхронизации в секундах")
    last_sync_time: Optional[datetime] = Field(None, description="Время последней синхронизации")


class ClassificationStatistics(BaseModel):
    """Статистика классификации."""
    
    total_classified: int = Field(default=0, description="Всего классифицировано")
    total_tasks: int = Field(default=0, description="Всего задач извлечено")
    average_confidence: float = Field(default=0.0, description="Средняя уверенность")
    classification_duration: float = Field(default=0.0, description="Длительность в секундах")
    model_used: Optional[str] = Field(None, description="Использованная модель")
