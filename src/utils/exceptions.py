"""
Пользовательские исключения для Telegram Message Classifier.

Определяет иерархию исключений для разных частей приложения.
"""


class TelegramClassifierError(Exception):
    """Базовое исключение для всех ошибок приложения."""
    
    def __init__(self, message: str, details: str = None):
        """
        Инициализирует исключение.
        
        Args:
            message: Основное сообщение об ошибке
            details: Дополнительные детали (опционально)
        """
        self.message = message
        self.details = details
        super().__init__(self.message)
    
    def __str__(self) -> str:
        """Возвращает строковое представление ошибки."""
        if self.details:
            return f"{self.message}\nDetails: {self.details}"
        return self.message


# ============================================================================
# Ошибки конфигурации
# ============================================================================

class ConfigError(TelegramClassifierError):
    """Базовое исключение для ошибок конфигурации."""
    pass


class ConfigFileNotFoundError(ConfigError):
    """Файл конфигурации не найден."""
    
    def __init__(self, config_path: str):
        super().__init__(
            f"Configuration file not found: {config_path}",
            "Please create a config.json file based on config.example.json"
        )


class ConfigValidationError(ConfigError):
    """Ошибка валидации конфигурации."""
    
    def __init__(self, field: str, reason: str):
        super().__init__(
            f"Configuration validation failed for field '{field}'",
            reason
        )


class MissingAPIKeyError(ConfigError):
    """Отсутствует обязательный API ключ."""
    
    def __init__(self, service: str):
        super().__init__(
            f"Missing API key for {service}",
            f"Please add the {service} API key to your configuration file"
        )


# ============================================================================
# Ошибки базы данных (Supabase)
# ============================================================================

class SupabaseError(TelegramClassifierError):
    """Базовое исключение для ошибок Supabase."""
    pass


class SupabaseConnectionError(SupabaseError):
    """Ошибка подключения к Supabase."""
    
    def __init__(self, reason: str = None):
        super().__init__(
            "Failed to connect to Supabase",
            reason or "Check your internet connection and Supabase credentials"
        )


class SupabaseAuthenticationError(SupabaseError):
    """Ошибка аутентификации в Supabase."""
    
    def __init__(self):
        super().__init__(
            "Supabase authentication failed",
            "Please check your Supabase URL and API key"
        )


class SupabaseQueryError(SupabaseError):
    """Ошибка выполнения запроса к Supabase."""
    
    def __init__(self, query: str, reason: str):
        super().__init__(
            f"Supabase query failed: {query}",
            reason
        )


class RecordNotFoundError(SupabaseError):
    """Запись не найдена в базе данных."""
    
    def __init__(self, table: str, identifier: str):
        super().__init__(
            f"Record not found in table '{table}'",
            f"Identifier: {identifier}"
        )


# ============================================================================
# Ошибки синхронизации Telegram
# ============================================================================

class TelegramSyncError(TelegramClassifierError):
    """Базовое исключение для ошибок синхронизации Telegram."""
    pass


class TelegramAuthenticationError(TelegramSyncError):
    """Ошибка аутентификации в Telegram."""
    
    def __init__(self, reason: str = None):
        super().__init__(
            "Telegram authentication failed",
            reason or "Please check your API credentials and try again"
        )


class TelegramAPIError(TelegramSyncError):
    """Ошибка API Telegram."""
    
    def __init__(self, error_code: int = None, message: str = None):
        details = f"Error code: {error_code}" if error_code else message
        super().__init__(
            "Telegram API error occurred",
            details
        )


class ChatNotFoundError(TelegramSyncError):
    """Указанный чат не найден."""
    
    def __init__(self, chat_id: str):
        super().__init__(
            f"Chat not found: {chat_id}",
            "Please verify the chat ID and ensure you have access to it"
        )


class MessageFetchError(TelegramSyncError):
    """Ошибка получения сообщений."""
    
    def __init__(self, reason: str):
        super().__init__(
            "Failed to fetch messages from Telegram",
            reason
        )


# ============================================================================
# Ошибки классификации (AI)
# ============================================================================

class ClassificationError(TelegramClassifierError):
    """Базовое исключение для ошибок классификации."""
    pass


class OpenAIError(ClassificationError):
    """Ошибка API OpenAI."""
    
    def __init__(self, reason: str):
        super().__init__(
            "OpenAI API error occurred",
            reason
        )


class OpenAIAuthenticationError(ClassificationError):
    """Ошибка аутентификации в OpenAI."""
    
    def __init__(self):
        super().__init__(
            "OpenAI authentication failed",
            "Please check your OpenAI API key"
        )


class OpenAIRateLimitError(ClassificationError):
    """Превышен лимит запросов к OpenAI."""
    
    def __init__(self, retry_after: int = None):
        details = f"Retry after {retry_after} seconds" if retry_after else "Please try again later"
        super().__init__(
            "OpenAI rate limit exceeded",
            details
        )


class ClassificationTimeoutError(ClassificationError):
    """Таймаут при классификации."""
    
    def __init__(self, timeout: int):
        super().__init__(
            f"Classification timed out after {timeout} seconds",
            "The AI service is not responding. Please try again later"
        )


class InvalidPromptError(ClassificationError):
    """Некорректный промпт для классификации."""
    
    def __init__(self, prompt_name: str):
        super().__init__(
            f"Invalid prompt: {prompt_name}",
            "Please check the prompt configuration"
        )


# ============================================================================
# Ошибки валидации
# ============================================================================

class ValidationError(TelegramClassifierError):
    """Базовое исключение для ошибок валидации."""
    pass


class InvalidURLError(ValidationError):
    """Некорректный URL."""
    
    def __init__(self, url: str):
        super().__init__(
            f"Invalid URL: {url}",
            "Please provide a valid URL format"
        )


class InvalidDateError(ValidationError):
    """Некорректная дата."""
    
    def __init__(self, date_str: str):
        super().__init__(
            f"Invalid date format: {date_str}",
            "Expected format: YYYY-MM-DD or ISO 8601"
        )


class InvalidMessageDataError(ValidationError):
    """Некорректные данные сообщения."""
    
    def __init__(self, reason: str):
        super().__init__(
            "Invalid message data",
            reason
        )


# ============================================================================
# Системные ошибки
# ============================================================================

class SystemError(TelegramClassifierError):
    """Базовое исключение для системных ошибок."""
    pass


class SingleInstanceViolationError(SystemError):
    """Попытка запуска второго экземпляра приложения."""
    
    def __init__(self):
        super().__init__(
            "Application is already running",
            "Only one instance of the application can run at a time"
        )


class AutostartError(SystemError):
    """Ошибка настройки автозапуска."""
    
    def __init__(self, reason: str):
        super().__init__(
            "Failed to configure autostart",
            reason
        )


class TrayIconError(SystemError):
    """Ошибка создания иконки в трее."""
    
    def __init__(self, reason: str):
        super().__init__(
            "Failed to create tray icon",
            reason
        )
