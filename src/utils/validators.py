"""
Валидаторы данных для Telegram Message Classifier.

Обеспечивает валидацию различных типов данных:
- Конфигурация
- API ключи
- URL
- Даты и времена
- Telegram данные
"""

import re
from typing import Any, Dict, List, Optional
from datetime import datetime
from urllib.parse import urlparse

from .exceptions import (
    ConfigValidationError,
    MissingAPIKeyError,
    InvalidURLError,
    InvalidDateError,
    InvalidMessageDataError
)


class ConfigValidator:
    """Валидатор конфигурации приложения."""
    
    REQUIRED_FIELDS = {
        'supabase': ['url', 'key'],
        'openai': ['api_key', 'model'],
        'telegram': ['api_id', 'api_hash'],
        'sync': ['interval_minutes', 'batch_size'],
        'classification': ['confidence_threshold']
    }
    
    @classmethod
    def validate(cls, config: Dict[str, Any]) -> None:
        """
        Валидирует конфигурацию приложения.
        
        Args:
            config: Словарь с конфигурацией
            
        Raises:
            ConfigValidationError: Если конфигурация некорректна
            MissingAPIKeyError: Если отсутствует API ключ
        """
        # Проверяем наличие обязательных секций
        for section, fields in cls.REQUIRED_FIELDS.items():
            if section not in config:
                raise ConfigValidationError(
                    section,
                    f"Missing required section: {section}"
                )
            
            # Проверяем наличие обязательных полей в секции
            for field in fields:
                if field not in config[section]:
                    raise ConfigValidationError(
                        f"{section}.{field}",
                        f"Missing required field: {field}"
                    )
                
                # Проверяем, что поле не пустое
                value = config[section][field]
                if value is None or (isinstance(value, str) and not value.strip()):
                    raise ConfigValidationError(
                        f"{section}.{field}",
                        f"Field cannot be empty: {field}"
                    )
        
        # Валидация специфичных полей
        cls._validate_supabase(config['supabase'])
        cls._validate_openai(config['openai'])
        cls._validate_telegram(config['telegram'])
        cls._validate_sync(config['sync'])
        cls._validate_classification(config['classification'])
    
    @classmethod
    def _validate_supabase(cls, supabase_config: Dict[str, Any]) -> None:
        """Валидирует конфигурацию Supabase."""
        url = supabase_config['url']
        if not URLValidator.is_valid(url):
            raise ConfigValidationError(
                'supabase.url',
                f"Invalid Supabase URL: {url}"
            )
        
        if not url.startswith('https://'):
            raise ConfigValidationError(
                'supabase.url',
                "Supabase URL must use HTTPS"
            )
        
        # Проверяем формат ключа
        key = supabase_config['key']
        if not key.startswith(('sb_publishable_', 'eyJ')):
            raise ConfigValidationError(
                'supabase.key',
                "Invalid Supabase key format"
            )
    
    @classmethod
    def _validate_openai(cls, openai_config: Dict[str, Any]) -> None:
        """Валидирует конфигурацию OpenAI."""
        api_key = openai_config['api_key']
        
        # Проверяем формат API ключа OpenAI
        if not api_key.startswith('sk-') and not api_key.startswith('sk_'):
            raise ConfigValidationError(
                'openai.api_key',
                "OpenAI API key must start with 'sk-' or 'sk_'"
            )
        
        # Проверяем модель
        model = openai_config['model']
        valid_models = ['gpt-4', 'gpt-4-turbo', 'gpt-4o', 'gpt-4o-mini', 'gpt-3.5-turbo']
        if model not in valid_models:
            raise ConfigValidationError(
                'openai.model',
                f"Invalid model. Must be one of: {', '.join(valid_models)}"
            )
    
    @classmethod
    def _validate_telegram(cls, telegram_config: Dict[str, Any]) -> None:
        """Валидирует конфигурацию Telegram."""
        api_id = telegram_config['api_id']
        api_hash = telegram_config['api_hash']
        
        # api_id должен быть числом
        if api_id and not isinstance(api_id, int):
            try:
                int(api_id)
            except (ValueError, TypeError):
                raise ConfigValidationError(
                    'telegram.api_id',
                    "API ID must be a number"
                )
        
        # api_hash должен быть 32-символьной строкой
        if api_hash and len(str(api_hash)) != 32:
            raise ConfigValidationError(
                'telegram.api_hash',
                "API hash must be 32 characters long"
            )
    
    @classmethod
    def _validate_sync(cls, sync_config: Dict[str, Any]) -> None:
        """Валидирует конфигурацию синхронизации."""
        interval = sync_config['interval_minutes']
        batch_size = sync_config['batch_size']
        
        if not isinstance(interval, int) or interval < 1:
            raise ConfigValidationError(
                'sync.interval_minutes',
                "Interval must be a positive integer"
            )
        
        if not isinstance(batch_size, int) or batch_size < 1 or batch_size > 100:
            raise ConfigValidationError(
                'sync.batch_size',
                "Batch size must be between 1 and 100"
            )
    
    @classmethod
    def _validate_classification(cls, classification_config: Dict[str, Any]) -> None:
        """Валидирует конфигурацию классификации."""
        threshold = classification_config['confidence_threshold']
        
        if not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1:
            raise ConfigValidationError(
                'classification.confidence_threshold',
                "Confidence threshold must be a number between 0 and 1"
            )


class URLValidator:
    """Валидатор URL."""
    
    @staticmethod
    def is_valid(url: str) -> bool:
        """
        Проверяет, является ли строка корректным URL.
        
        Args:
            url: URL для проверки
            
        Returns:
            bool: True, если URL корректен
        """
        try:
            result = urlparse(url)
            return all([result.scheme, result.netloc])
        except Exception:
            return False
    
    @staticmethod
    def validate(url: str) -> None:
        """
        Валидирует URL, выбрасывает исключение при ошибке.
        
        Args:
            url: URL для проверки
            
        Raises:
            InvalidURLError: Если URL некорректен
        """
        if not URLValidator.is_valid(url):
            raise InvalidURLError(url)
    
    @staticmethod
    def extract_urls(text: str) -> List[str]:
        """
        Извлекает все URL из текста.
        
        Args:
            text: Текст для поиска URL
            
        Returns:
            List[str]: Список найденных URL
        """
        # Регулярное выражение для поиска URL
        url_pattern = r'https?://(?:www\.)?[-a-zA-Z0-9@:%._\+~#=]{1,256}\.[a-zA-Z0-9()]{1,6}\b(?:[-a-zA-Z0-9()@:%_\+.~#?&/=]*)'
        urls = re.findall(url_pattern, text)
        
        # Фильтруем только валидные URL
        return [url for url in urls if URLValidator.is_valid(url)]


class DateValidator:
    """Валидатор дат и времени."""
    
    SUPPORTED_FORMATS = [
        '%Y-%m-%d',
        '%Y-%m-%d %H:%M:%S',
        '%Y-%m-%dT%H:%M:%S',
        '%Y-%m-%dT%H:%M:%S.%f',
        '%Y-%m-%dT%H:%M:%S%z',
        '%d.%m.%Y',
        '%d.%m.%Y %H:%M',
    ]
    
    @classmethod
    def parse(cls, date_str: str) -> Optional[datetime]:
        """
        Парсит строку с датой в различных форматах.
        
        Args:
            date_str: Строка с датой
            
        Returns:
            Optional[datetime]: Распарсенная дата или None
        """
        for fmt in cls.SUPPORTED_FORMATS:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        
        # Пробуем ISO формат
        try:
            return datetime.fromisoformat(date_str.replace('Z', '+00:00'))
        except Exception:
            return None
    
    @classmethod
    def validate(cls, date_str: str) -> datetime:
        """
        Валидирует и парсит дату, выбрасывает исключение при ошибке.
        
        Args:
            date_str: Строка с датой
            
        Returns:
            datetime: Распарсенная дата
            
        Raises:
            InvalidDateError: Если дата некорректна
        """
        result = cls.parse(date_str)
        if result is None:
            raise InvalidDateError(date_str)
        return result


class TelegramMessageValidator:
    """Валидатор данных Telegram сообщений."""
    
    @staticmethod
    def validate_message_data(message_data: Dict[str, Any]) -> None:
        """
        Валидирует данные Telegram сообщения.
        
        Args:
            message_data: Данные сообщения
            
        Raises:
            InvalidMessageDataError: Если данные некорректны
        """
        required_fields = ['id', 'date', 'message']
        
        for field in required_fields:
            if field not in message_data:
                raise InvalidMessageDataError(
                    f"Missing required field: {field}"
                )
        
        # Проверяем тип ID
        if not isinstance(message_data['id'], int):
            raise InvalidMessageDataError(
                "Message ID must be an integer"
            )
        
        # Проверяем дату
        if not isinstance(message_data['date'], datetime):
            raise InvalidMessageDataError(
                "Date must be a datetime object"
            )
    
    @staticmethod
    def validate_sender_data(sender_data: Dict[str, Any]) -> None:
        """
        Валидирует данные отправителя.
        
        Args:
            sender_data: Данные отправителя
            
        Raises:
            InvalidMessageDataError: Если данные некорректны
        """
        if 'id' not in sender_data:
            raise InvalidMessageDataError(
                "Sender data must include 'id'"
            )
        
        if not isinstance(sender_data['id'], int):
            raise InvalidMessageDataError(
                "Sender ID must be an integer"
            )


class APIKeyValidator:
    """Валидатор API ключей."""
    
    @staticmethod
    def validate_supabase_key(key: str) -> None:
        """Валидирует ключ Supabase."""
        if not key or not isinstance(key, str):
            raise MissingAPIKeyError("Supabase")
        
        if not key.startswith(('sb_publishable_', 'eyJ')):
            raise ConfigValidationError(
                'supabase_key',
                "Invalid Supabase key format"
            )
    
    @staticmethod
    def validate_openai_key(key: str) -> None:
        """Валидирует ключ OpenAI."""
        if not key or not isinstance(key, str):
            raise MissingAPIKeyError("OpenAI")
        
        if not key.startswith(('sk-', 'sk_')):
            raise ConfigValidationError(
                'openai_key',
                "OpenAI API key must start with 'sk-' or 'sk_'"
            )
    
    @staticmethod
    def validate_telegram_credentials(api_id: Any, api_hash: str) -> None:
        """Валидирует учетные данные Telegram."""
        if not api_id:
            raise MissingAPIKeyError("Telegram API ID")
        
        if not api_hash:
            raise MissingAPIKeyError("Telegram API Hash")
        
        # Проверяем формат
        try:
            int(api_id)
        except (ValueError, TypeError):
            raise ConfigValidationError(
                'telegram_api_id',
                "API ID must be a number"
            )
        
        # API Hash (обычно 32 символа, но может быть 33)
        if not (32 <= len(api_hash) <= 33):
            raise ConfigValidationError(
                'telegram_api_hash',
                'API hash must be 32-33 characters long'
            )
