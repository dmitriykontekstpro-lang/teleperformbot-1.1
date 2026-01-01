"""
Тестовое приложение для демонстрации Telegram интеграции.

Простое Qt приложение с кнопкой для авторизации и синхронизации.

Использование:
    python test_telegram_app.py            # Обычный режим
    python test_telegram_app.py --debug    # Debug-режим с подробными логами
"""

import sys
import asyncio
import argparse
import traceback
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout,
    QPushButton, QLabel, QTextEdit, QGroupBox, QMessageBox
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QFont

from src.config.config_manager import config
from src.database.supabase_client import SupabaseClient
from src.telegram.telegram_sync import TelegramSync
from src.telegram.auth_dialog import TelegramAuthDialog
from src.utils.logger import get_logger, LoggerManager

logger = get_logger(__name__)

# Глобальная переменная для debug режима
DEBUG_MODE = False


def debug_print(message: str, level: str = "INFO"):
    """
    Выводит debug сообщение в консоль.
    
    Args:
        message: Сообщение для вывода
        level: Уровень (INFO, WARNING, ERROR, DEBUG)
    """
    if not DEBUG_MODE and level == "DEBUG":
        return
    
    colors = {
        "INFO": "\033[36m",      # Cyan
        "WARNING": "\033[33m",   # Yellow
        "ERROR": "\033[31m",     # Red
        "DEBUG": "\033[90m",     # Gray
        "SUCCESS": "\033[32m"    # Green
    }
    reset = "\033[0m"
    
    color = colors.get(level, "")
    print(f"{color}[{level}] {message}{reset}")


class SyncWorker(QThread):
    """Worker для синхронизации сообщений."""
    
    sync_complete = pyqtSignal(object)  # SyncStatistics
    sync_error = pyqtSignal(str)
    
    def __init__(self, sync: TelegramSync, chat: str, limit: int):
        super().__init__()
        self.sync = sync
        self.chat = chat
        self.limit = limit
    
    def run(self):
        """Выполняет синхронизацию."""
        debug_print(f"Starting sync worker for chat: {self.chat}, limit: {self.limit}", "DEBUG")
        
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            debug_print("Calling sync_messages...", "DEBUG")
            stats = loop.run_until_complete(
                self.sync.sync_messages(self.chat, self.limit)
            )
            debug_print(f"Sync completed: {stats.new_messages} new messages", "SUCCESS")
            self.sync_complete.emit(stats)
            
        except Exception as e:
            error_msg = str(e)
            logger.error(f"Sync failed: {e}")
            debug_print(f"Sync error: {error_msg}", "ERROR")
            
            if DEBUG_MODE:
                debug_print("Full traceback:", "ERROR")
                traceback.print_exc()
            
            self.sync_error.emit(error_msg)
            
        finally:
            loop.close()
            debug_print("Sync worker finished", "DEBUG")


class TelegramTestApp(QMainWindow):
    """Тестовое приложение для Telegram интеграции."""
    
    def __init__(self):
        super().__init__()
        self.sync = None
        self.supabase_client = None
        self.setup_ui()
        self.init_clients()
    
    def setup_ui(self):
        """Настраивает UI."""
        self.setWindowTitle("Telegram Message Classifier - Test")
        self.setMinimumSize(600, 700)
        
        # Центральный виджет
        central = QWidget()
        self.setCentralWidget(central)
        
        layout = QVBoxLayout()
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # Заголовок
        title = QLabel("📱 Telegram Integration Test")
        title_font = QFont("Segoe UI", 16, QFont.Weight.Bold)
        title.setFont(title_font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        
        # Группа авторизации
        auth_group = QGroupBox("Авторизация")
        auth_layout = QVBoxLayout()
        
        self.auth_status = QLabel("❌ Не авторизован")
        self.auth_status.setStyleSheet("font-size: 13px; padding: 5px;")
        auth_layout.addWidget(self.auth_status)
        
        self.auth_btn = QPushButton("🔐 Авторизоваться в Telegram")
        self.auth_btn.setFixedHeight(45)
        self.auth_btn.clicked.connect(self.show_auth_dialog)
        auth_layout.addWidget(self.auth_btn)
        
        auth_group.setLayout(auth_layout)
        layout.addWidget(auth_group)
        
        # Группа синхронизации
        sync_group = QGroupBox("Синхронизация сообщений")
        sync_layout = QVBoxLayout()
        
        chat_label = QLabel(f"📢 Чат: Becauseflatsucks")
        chat_label.setStyleSheet("font-size: 12px; color: #666;")
        sync_layout.addWidget(chat_label)
        
        self.sync_btn = QPushButton("📥 Синхронизировать сообщения")
        self.sync_btn.setFixedHeight(45)
        self.sync_btn.setEnabled(False)
        self.sync_btn.clicked.connect(self.sync_messages)
        sync_layout.addWidget(self.sync_btn)
        
        self.sync_status = QLabel("Ожидание...")
        self.sync_status.setStyleSheet("font-size: 12px; color: #888;")
        sync_layout.addWidget(self.sync_status)
        
        sync_group.setLayout(sync_layout)
        layout.addWidget(sync_group)
        
        # Группа статистики
        stats_group = QGroupBox("Статистика базы данных")
        stats_layout = QVBoxLayout()
        
        self.stats_label = QLabel("Загрузка...")
        self.stats_label.setStyleSheet("font-size: 12px;")
        self.stats_label.setWordWrap(True)
        stats_layout.addWidget(self.stats_label)
        
        refresh_stats_btn = QPushButton("🔄 Обновить статистику")
        refresh_stats_btn.clicked.connect(self.update_stats)
        stats_layout.addWidget(refresh_stats_btn)
        
        stats_group.setLayout(stats_layout)
        layout.addWidget(stats_group)
        
        # Лог
        log_group = QGroupBox("Лог")
        log_layout = QVBoxLayout()
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(200)
        log_layout.addWidget(self.log_text)
        
        log_group.setLayout(log_layout)
        layout.addWidget(log_group)
        
        layout.addStretch()
        
        central.setLayout(layout)
        
        self.apply_style()
    
    def apply_style(self):
        """Применяет стили Windows 11."""
        self.setStyleSheet("""
            QMainWindow {
                background-color: #f3f3f3;
            }
            
            QGroupBox {
                background-color: white;
                border: 1px solid #e0e0e0;
                border-radius: 8px;
                margin-top: 10px;
                padding: 15px;
                font-size: 13px;
                font-weight: bold;
            }
            
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
            
            QPushButton {
                background-color: #0078d4;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 10px;
                font-size: 14px;
                font-weight: bold;
            }
            
            QPushButton:hover {
                background-color: #1084d8;
            }
            
            QPushButton:pressed {
                background-color: #005a9e;
            }
            
            QPushButton:disabled {
                background-color: #cccccc;
                color: #666666;
            }
            
            QTextEdit {
                background-color: #fafafa;
                border: 1px solid #e0e0e0;
                border-radius: 4px;
                padding: 8px;
                font-family: 'Consolas', monospace;
                font-size: 11px;
            }
        """)
    
    def init_clients(self):
        """Инициализирует клиенты."""
        debug_print("Initializing clients...", "INFO")
        
        try:
            # Загружаем конфигурацию
            debug_print("Loading configuration from config.example.json", "DEBUG")
            config.load("config.example.json")
            debug_print("Configuration loaded successfully", "SUCCESS")
            
            # Создаем Supabase клиент
            debug_print(f"Creating Supabase client: {config.supabase_url}", "DEBUG")
            self.supabase_client = SupabaseClient(
                config.supabase_url,
                config.supabase_key
            )
            debug_print("Supabase client created", "SUCCESS")
            
            # Создаем Telegram sync
            debug_print(f"Creating Telegram sync (API ID: {config.telegram_api_id})", "DEBUG")
            self.sync = TelegramSync(
                config.telegram_api_id,
                config.telegram_api_hash,
                supabase_client=self.supabase_client
            )
            debug_print("Telegram sync created", "SUCCESS")
            
            self.log("✅ Клиенты инициализированы")
            self.update_stats()
            
            # Подключаемся к Telegram
            self.connect_telegram()
            
        except Exception as e:
            error_msg = f"❌ Ошибка инициализации: {e}"
            self.log(error_msg)
            logger.error(f"Init failed: {e}")
            debug_print(f"Initialization error: {e}", "ERROR")
            
            if DEBUG_MODE:
                debug_print("Full traceback:", "ERROR")
                traceback.print_exc()
    
    def connect_telegram(self):
        """Подключается к Telegram."""
        debug_print("Connecting to Telegram...", "INFO")
        
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
            debug_print("Running async connect...", "DEBUG")
            loop.run_until_complete(self.sync.connect())
            
            if self.sync.is_authorized:
                debug_print("Already authorized!", "SUCCESS")
                self.on_auth_success()
            else:
                debug_print("Authorization required", "WARNING")
                self.log("⚠️ Требуется авторизация в Telegram")
            
            loop.close()
            
        except Exception as e:
            error_msg = f"❌ Ошибка подключения: {e}"
            self.log(error_msg)
            logger.error(f"Connection failed: {e}")
            debug_print(f"Connection error: {e}", "ERROR")
            
            if DEBUG_MODE:
                debug_print("Full traceback:", "ERROR")
                traceback.print_exc()
    
    def show_auth_dialog(self):
        """Показывает диалог авторизации."""
        debug_print("Opening auth dialog...", "INFO")
        dialog = TelegramAuthDialog(
            self.sync,
            parent=self,
            on_success=self.on_auth_success
        )
        result = dialog.exec()
        debug_print(f"Auth dialog closed with result: {result}", "DEBUG")
    
    def on_auth_success(self):
        """Обработчик успешной авторизации."""
        debug_print("Authorization successful!", "SUCCESS")
        self.auth_status.setText("✅ Авторизован")
        self.auth_status.setStyleSheet("font-size: 13px; padding: 5px; color: #107c10;")
        self.auth_btn.setText("✅ Авторизован")
        self.auth_btn.setEnabled(False)
        self.sync_btn.setEnabled(True)
        self.log("✅ Успешная авторизация в Telegram!")
    
    def sync_messages(self):
        """Синхронизирует сообщения."""
        debug_print("Starting message sync...", "INFO")
        self.sync_btn.setEnabled(False)
        self.sync_status.setText("⏳ Синхронизация...")
        self.log("▶️ Начало синхронизации...")
        
        # Запускаем worker
        debug_print("Creating sync worker...", "DEBUG")
        self.sync_worker = SyncWorker(self.sync, "Becauseflatsucks", 50)
        self.sync_worker.sync_complete.connect(self.on_sync_complete)
        self.sync_worker.sync_error.connect(self.on_sync_error)
        self.sync_worker.start()
        debug_print("Sync worker started", "DEBUG")
    
    def on_sync_complete(self, stats):
        """Обработчик завершения синхронизации."""
        debug_print(
            f"Sync completed - Total: {stats.total_messages}, "
            f"New: {stats.new_messages}, Errors: {stats.errors}, "
            f"Duration: {stats.sync_duration:.2f}s",
            "SUCCESS"
        )
        
        self.sync_btn.setEnabled(True)
        self.sync_status.setText(
            f"✅ Загружено: {stats.new_messages} новых из {stats.total_messages} "
            f"({stats.sync_duration:.1f}с)"
        )
        self.sync_status.setStyleSheet("font-size: 12px; color: #107c10;")
        
        self.log(
            f"✅ Синхронизация завершена:\n"
            f"   Всего: {stats.total_messages}\n"
            f"   Новых: {stats.new_messages}\n"
            f"   Ошибок: {stats.errors}\n"
            f"   Время: {stats.sync_duration:.2f}с"
        )
        
        # Обновляем статистику
        self.update_stats()
    
    def on_sync_error(self, error: str):
        """Обработчик ошибки синхронизации."""
        debug_print(f"Sync error occurred: {error}", "ERROR")
        
        self.sync_btn.setEnabled(True)
        self.sync_status.setText(f"❌ Ошибка: {error}")
        self.sync_status.setStyleSheet("font-size: 12px; color: #e81123;")
        self.log(f"❌ Ошибка синхронизации: {error}")
    
    def update_stats(self):
        """Обновляет статистику БД."""
        if not self.supabase_client:
            debug_print("Supabase client not initialized, skipping stats update", "WARNING")
            return
        
        try:
            debug_print("Fetching database statistics...", "DEBUG")
            stats = self.supabase_client.get_statistics()
            
            debug_print(
                f"Stats - Messages: {stats.get('total_messages', 0)}, "
                f"Classifications: {stats.get('total_classifications', 0)}, "
                f"Tasks: {stats.get('total_tasks', 0)}",
                "DEBUG"
            )
            
            self.stats_label.setText(
                f"📊 Сообщений: {stats.get('total_messages', 0)}\n"
                f"🏷️ Классификаций: {stats.get('total_classifications', 0)}\n"
                f"✅ Задач: {stats.get('total_tasks', 0)}"
            )
            
        except Exception as e:
            self.stats_label.setText(f"❌ Ошибка загрузки статистики")
            logger.error(f"Stats error: {e}")
            debug_print(f"Error fetching stats: {e}", "ERROR")
            
            if DEBUG_MODE:
                traceback.print_exc()
    
    def log(self, message: str):
        """Добавляет сообщение в лог."""
        self.log_text.append(message)
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )
    
    def closeEvent(self, event):
        """Обработчик закрытия приложения."""
        debug_print("Application closing...", "INFO")
        
        if self.sync and self.sync.client:
            debug_print("Disconnecting from Telegram...", "DEBUG")
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(self.sync.disconnect())
            loop.close()
            debug_print("Telegram disconnected", "SUCCESS")
        
        event.accept()


def main():
    """Точка входа приложения."""
    global DEBUG_MODE
    
    # Парсим аргументы командной строки
    parser = argparse.ArgumentParser(
        description="Telegram Message Classifier - Test Application"
    )
    parser.add_argument(
        '--debug',
        action='store_true',
        help='Enable debug mode with verbose console output'
    )
    
    args = parser.parse_args()
    DEBUG_MODE = args.debug
    
    # Настраиваем уровень логирования
    if DEBUG_MODE:
        LoggerManager.set_level('DEBUG')
        debug_print("=" * 60, "DEBUG")
        debug_print("DEBUG MODE ENABLED", "SUCCESS")
        debug_print("=" * 60, "DEBUG")
        print("\n🐛 Debug mode activated!")
        print("📋 All operations will be logged to console\n")
    else:
        LoggerManager.set_level('INFO')
    
    debug_print("Starting Telegram Message Classifier Test App...", "INFO")
    
    try:
        app = QApplication(sys.argv)
        
        # Устанавливаем шрифт Segoe UI для Windows 11
        app.setFont(QFont("Segoe UI", 10))
        debug_print("Qt Application initialized", "DEBUG")
        
        window = TelegramTestApp()
        window.show()
        debug_print("Main window created and shown", "DEBUG")
        
        debug_print("Entering Qt event loop...", "DEBUG")
        exit_code = app.exec()
        
        debug_print(f"Application exited with code: {exit_code}", "INFO")
        sys.exit(exit_code)
        
    except Exception as e:
        debug_print(f"Fatal error: {e}", "ERROR")
        if DEBUG_MODE:
            debug_print("Full traceback:", "ERROR")
            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
