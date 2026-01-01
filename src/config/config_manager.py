"""
Менеджер конфигурации для Telegram Message Classifier.

Обеспечивает:
- Загрузку и сохранение конфигурации
- Валидацию настроек
- Безопасный доступ к API ключам
- Шифрование чувствительных данных (опционально)
"""

import json
from pathlib import Path
from typing import Any, Dict, Optional
from cryptography.fernet import Fernet
import base64

from ..utils.logger import get_logger
from ..utils.exceptions import (
    ConfigFileNotFoundError,
    ConfigValidationError,
    MissingAPIKeyError
)
from ..utils.validators import ConfigValidator

logger = get_logger(__name__)


class ConfigManager:
    """Менеджер конфигурации приложения."""
    
    _instance: Optional['ConfigManager'] = None
    _config: Dict[str, Any] = {}
    _config_path: Optional[Path] = None
    _encryption_key: Optional[bytes] = None
    
    def __new__(cls):
        """Singleton pattern."""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        """Инициализация менеджера."""
        if not hasattr(self, '_initialized'):
            self._initialized = False
    
    def load(self, config_path: str = "config.json") -> None:
        """
        Загружает конфигурацию из файла.
        
        Args:
            config_path: Путь к файлу конфигурации
            
        Raises:
            ConfigFileNotFoundError: Если файл не найден
            ConfigValidationError: Если конфигурация некорректна
        """
        self._config_path = Path(config_path)
        
        # Проверяем существование файла
        if not self._config_path.exists():
            logger.warning(f"Config file not found: {config_path}")
            
            # Пробуем найти example файл
            example_path = Path("config.example.json")
            if example_path.exists():
                logger.info(f"Loading example config from {example_path}")
                self._config_path = example_path
            else:
                raise ConfigFileNotFoundError(str(self._config_path))
        
        try:
            with open(self._config_path, 'r', encoding='utf-8') as f:
                self._config = json.load(f)
            
            logger.info(f"Configuration loaded from {self._config_path}")
            
            # Валидируем конфигурацию
            ConfigValidator.validate(self._config)
            
            self._initialized = True
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse config file: {e}")
            raise ConfigValidationError(
                "config_file",
                f"Invalid JSON format: {e}"
            )
        except Exception as e:
            logger.error(f"Failed to load config: {e}")
            raise
    
    def save(self, config_path: Optional[str] = None) -> None:
        """
        Сохраняет конфигурацию в файл.
        
        Args:
            config_path: Путь к файлу (если None, используется текущий)
        """
        save_path = Path(config_path) if config_path else self._config_path
        
        if save_path is None:
            save_path = Path("config.json")
        
        try:
            with open(save_path, 'w', encoding='utf-8') as f:
                json.dump(self._config, f, indent=2, ensure_ascii=False)
            
            logger.info(f"Configuration saved to {save_path}")
            
        except Exception as e:
            logger.error(f"Failed to save config: {e}")
            raise
    
    def get(self, key: str, default: Any = None) -> Any:
        """
        Получает значение из конфигурации.
        
        Args:
            key: Ключ в формате "section.field" или "field"
            default: Значение по умолчанию
            
        Returns:
            Any: Значение из конфигурации
        """
        if not self._initialized:
            logger.warning("Config not initialized, loading default config")
            self.load()
        
        # Поддержка вложенных ключей (section.field)
        keys = key.split('.')
        value = self._config
        
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        
        return value
    
    def set(self, key: str, value: Any) -> None:
        """
        Устанавливает значение в конфигурации.
        
        Args:
            key: Ключ в формате "section.field" или "field"
            value: Значение
        """
        if not self._initialized:
            self.load()
        
        # Поддержка вложенных ключей
        keys = key.split('.')
        config = self._config
        
        # Проходим по всем ключам кроме последнего
        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]
        
        # Устанавливаем значение
        config[keys[-1]] = value
        
        logger.debug(f"Config value set: {key} = {value}")
    
    # ========================================================================
    # Удобные методы для доступа к часто используемым настройкам
    # ========================================================================
    
    @property
    def supabase_url(self) -> str:
        """Возвращает URL Supabase."""
        return self.get('supabase.url')
    
    @property
    def supabase_key(self) -> str:
        """Возвращает ключ Supabase."""
        return self.get('supabase.key')
    
    @property
    def openai_api_key(self) -> str:
        """Возвращает ключ OpenAI."""
        return self.get('openai.api_key')
    
    @property
    def openai_model(self) -> str:
        """Возвращает модель OpenAI."""
        return self.get('openai.model', 'gpt-4o-mini')
    
    @property
    def telegram_api_id(self) -> int:
        """Возвращает API ID Telegram."""
        api_id = self.get('telegram.api_id')
        return int(api_id) if api_id else None
    
    @property
    def telegram_api_hash(self) -> str:
        """Возвращает API Hash Telegram."""
        return self.get('telegram.api_hash')
    
    @property
    def telegram_phone(self) -> Optional[str]:
        """Возвращает номер телефона для Telegram."""
        return self.get('telegram.phone')
    
    @property
    def telegram_chat_id(self) -> Optional[str]:
        """Возвращает ID чата Telegram."""
        return self.get('telegram.chat_id')
    
    @property
    def sync_interval_minutes(self) -> int:
        """Возвращает интервал синхронизации в минутах."""
        return self.get('sync.interval_minutes', 5)
    
    @property
    def sync_auto_start(self) -> bool:
        """Возвращает флаг автозапуска синхронизации."""
        return self.get('sync.auto_start', True)
    
    @property
    def sync_batch_size(self) -> int:
        """Возвращает размер батча синхронизации."""
        return self.get('sync.batch_size', 20)
    
    @property
    def classification_auto_classify(self) -> bool:
        """Возвращает флаг автоматической классификации."""
        return self.get('classification.auto_classify', True)
    
    @property
    def classification_confidence_threshold(self) -> float:
        """Возвращает порог уверенности классификации."""
        return self.get('classification.confidence_threshold', 0.7)
    
    @property
    def ui_theme(self) -> str:
        """Возвращает тему UI."""
        return self.get('ui.theme', 'dark')
    
    @property
    def ui_minimize_to_tray(self) -> bool:
        """Возвращает флаг минимизации в трей."""
        return self.get('ui.minimize_to_tray', True)
    
    @property
    def system_autostart(self) -> bool:
        """Возвращает флаг автозапуска системы."""
        return self.get('system.autostart', False)
    
    @property
    def system_log_level(self) -> str:
        """Возвращает уровень логирования."""
        return self.get('system.log_level', 'INFO')
    
    # ========================================================================
    # Шифрование (опционально для будущего использования)
    # ========================================================================
    
    def _generate_encryption_key(self) -> bytes:
        """Генерирует ключ шифрования."""
        return Fernet.generate_key()
    
    def _encrypt_value(self, value: str) -> str:
        """Шифрует значение."""
        if self._encryption_key is None:
            self._encryption_key = self._generate_encryption_key()
        
        fernet = Fernet(self._encryption_key)
        encrypted = fernet.encrypt(value.encode())
        return base64.b64encode(encrypted).decode()
    
    def _decrypt_value(self, encrypted_value: str) -> str:
        """Дешифрует значение."""
        if self._encryption_key is None:
            raise ValueError("Encryption key not set")
        
        fernet = Fernet(self._encryption_key)
        encrypted = base64.b64decode(encrypted_value.encode())
        return fernet.decrypt(encrypted).decode()
    
    # ========================================================================
    # Вспомогательные методы
    # ========================================================================
    
    def reload(self) -> None:
        """Перезагружает конфигурацию из файла."""
        if self._config_path:
            logger.info("Reloading configuration...")
            self.load(str(self._config_path))
        else:
            logger.warning("Cannot reload: config path not set")
    
    def get_all(self) -> Dict[str, Any]:
        """
        Возвращает всю конфигурацию.
        
        Returns:
            Dict[str, Any]: Полная конфигурация
        """
        return self._config.copy()
    
    def reset_to_defaults(self) -> None:
        """Сбрасывает конфигурацию к значениям по умолчанию."""
        logger.info("Resetting configuration to defaults")
        example_path = Path("config.example.json")
        if example_path.exists():
            self.load(str(example_path))
        else:
            logger.warning("Example config not found, creating minimal config")
            self._config = self._get_minimal_config()
    
    def _get_minimal_config(self) -> Dict[str, Any]:
        """Возвращает минимальную конфигурацию."""
        return {
            "supabase": {"url": "", "key": ""},
            "openai": {"api_key": "", "model": "gpt-4o-mini"},
            "telegram": {"api_id": "", "api_hash": "", "phone": "", "chat_id": ""},
            "sync": {"interval_minutes": 5, "auto_start": False, "batch_size": 20},
            "classification": {"auto_classify": True, "confidence_threshold": 0.7},
            "ui": {"theme": "dark", "minimize_to_tray": True},
            "system": {"autostart": False, "log_level": "INFO"}
        }


# Глобальный экземпляр конфигурации
config = ConfigManager()
