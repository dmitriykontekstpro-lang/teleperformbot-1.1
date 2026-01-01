"""
Система логирования для Telegram Message Classifier.

Обеспечивает централизованное логирование с поддержкой:
- Ротации логов
- Разных уровней логирования
- Форматирования сообщений
- Логов в файл и консоль
"""

import logging
import sys
import os
from pathlib import Path
from logging.handlers import RotatingFileHandler
from datetime import datetime
from typing import Optional


class ColoredFormatter(logging.Formatter):
    """Форматтер с цветным выводом для консоли."""
    
    # ANSI цветовые коды
    COLORS = {
        'DEBUG': '\033[36m',      # Cyan
        'INFO': '\033[32m',       # Green
        'WARNING': '\033[33m',    # Yellow
        'ERROR': '\033[31m',      # Red
        'CRITICAL': '\033[35m',   # Magenta
        'RESET': '\033[0m'        # Reset
    }
    
    def format(self, record: logging.LogRecord) -> str:
        """Форматирует запись с цветом для консоли."""
        log_color = self.COLORS.get(record.levelname, self.COLORS['RESET'])
        reset_color = self.COLORS['RESET']
        
        # Добавляем цвет к уровню логирования
        record.levelname = f"{log_color}{record.levelname}{reset_color}"
        
        return super().format(record)


class LoggerManager:
    """Менеджер системы логирования."""
    
    _loggers: dict[str, logging.Logger] = {}
    _initialized: bool = False
    _log_dir: Optional[Path] = None
    
    @classmethod
    def initialize(
        cls,
        log_dir: str = "logs",
        log_level: str = "INFO",
        max_bytes: int = 10 * 1024 * 1024,  # 10 MB
        backup_count: int = 5
    ) -> None:
        """
        Инициализирует систему логирования.
        
        Args:
            log_dir: Директория для хранения логов
            log_level: Уровень логирования (DEBUG, INFO, WARNING, ERROR, CRITICAL)
            max_bytes: Максимальный размер файла лога перед ротацией
            backup_count: Количество резервных копий логов
        """
        if cls._initialized:
            return
        
        # Если путь дефолтный ("logs"), используем системную папку пользователя
        if log_dir == "logs":
            app_data = os.getenv('APPDATA')
            if app_data:
                log_dir = os.path.join(app_data, 'TelePerformbot', 'logs')
            else:
                log_dir = os.path.join(os.path.expanduser("~"), '.teleperformbot', 'logs')
        
        # Создаем директорию для логов
        cls._log_dir = Path(log_dir)
        cls._log_dir.mkdir(parents=True, exist_ok=True)
        
        # Устанавливаем уровень логирования
        cls._log_level = getattr(logging, log_level.upper(), logging.INFO)
        cls._max_bytes = max_bytes
        cls._backup_count = backup_count
        
        cls._initialized = True
        
        # Получаем корневой логгер
        root_logger = logging.getLogger()
        root_logger.setLevel(cls._log_level)
        
        # Очищаем существующие обработчики
        root_logger.handlers.clear()
    
    @classmethod
    def get_logger(cls, name: str) -> logging.Logger:
        """
        Получает или создает логгер с указанным именем.
        
        Args:
            name: Имя логгера (обычно __name__ модуля)
            
        Returns:
            logging.Logger: Настроенный логгер
        """
        if not cls._initialized:
            cls.initialize()
        
        if name in cls._loggers:
            return cls._loggers[name]
        
        logger = logging.getLogger(name)
        logger.setLevel(cls._log_level)
        
        # Предотвращаем дублирование логов
        logger.propagate = False
        
        # Добавляем обработчики
        cls._add_handlers(logger, name)
        
        cls._loggers[name] = logger
        return logger
    
    @classmethod
    def _add_handlers(cls, logger: logging.Logger, name: str) -> None:
        """
        Добавляет обработчики к логгеру.
        
        Args:
            logger: Логгер
            name: Имя логгера
        """
        # Формат для файлового лога (более детальный)
        file_format = logging.Formatter(
            fmt='%(asctime)s | %(name)-25s | %(levelname)-8s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        
        # Формат для консольного лога (более компактный)
        console_format = ColoredFormatter(
            fmt='%(asctime)s | %(levelname)-8s | %(message)s',
            datefmt='%H:%M:%S'
        )
        
        # Обработчик для файла (с ротацией)
        log_file = cls._log_dir / f"{name.replace('.', '_')}.log"
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=cls._max_bytes,
            backupCount=cls._backup_count,
            encoding='utf-8'
        )
        file_handler.setLevel(cls._log_level)
        file_handler.setFormatter(file_format)
        logger.addHandler(file_handler)
        
        # Обработчик для консоли
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(cls._log_level)
        console_handler.setFormatter(console_format)
        logger.addHandler(console_handler)
        
        # Дополнительный обработчик для общего лога
        general_log = cls._log_dir / "application.log"
        general_handler = RotatingFileHandler(
            general_log,
            maxBytes=cls._max_bytes,
            backupCount=cls._backup_count,
            encoding='utf-8'
        )
        general_handler.setLevel(cls._log_level)
        general_handler.setFormatter(file_format)
        logger.addHandler(general_handler)
    
    @classmethod
    def set_level(cls, level: str) -> None:
        """
        Устанавливает уровень логирования для всех логгеров.
        
        Args:
            level: Уровень логирования (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        """
        log_level = getattr(logging, level.upper(), logging.INFO)
        cls._log_level = log_level
        
        # Обновляем уровень для всех существующих логгеров
        for logger in cls._loggers.values():
            logger.setLevel(log_level)
            for handler in logger.handlers:
                handler.setLevel(log_level)
    
    @classmethod
    def cleanup_old_logs(cls, days: int = 7) -> int:
        """
        Удаляет старые файлы логов.
        
        Args:
            days: Количество дней, после которых логи считаются старыми
            
        Returns:
            int: Количество удаленных файлов
        """
        if not cls._log_dir or not cls._log_dir.exists():
            return 0
        
        deleted_count = 0
        cutoff_time = datetime.now().timestamp() - (days * 24 * 3600)
        
        for log_file in cls._log_dir.glob("*.log*"):
            if log_file.stat().st_mtime < cutoff_time:
                try:
                    log_file.unlink()
                    deleted_count += 1
                except Exception as e:
                    print(f"Failed to delete {log_file}: {e}")
        
        return deleted_count


# Удобная функция для быстрого получения логгера
def get_logger(name: str) -> logging.Logger:
    """
    Получает логгер с указанным именем.
    
    Args:
        name: Имя логгера (обычно __name__)
        
    Returns:
        logging.Logger: Настроенный логгер
    
    Example:
        >>> from src.utils.logger import get_logger
        >>> logger = get_logger(__name__)
        >>> logger.info("Application started")
    """
    return LoggerManager.get_logger(name)


# Инициализация при импорте
LoggerManager.initialize()
