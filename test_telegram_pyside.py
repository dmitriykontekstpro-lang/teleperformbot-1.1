"""
Тестовое приложение для демонстрации Telegram интеграции.

Простое Qt приложение с кнопкой для авторизации и синхронизации.
Версия с PySide6 (вместо PyQt6) для лучшей совместимости с Windows.

Использование:
    python test_telegram_pyside.py            # Обычный режим
    python test_telegram_pyside.py --debug    # Debug-режим с подробными логами
"""

import sys
import os
import asyncio
import argparse
import traceback
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QTextEdit, QGroupBox, QMessageBox,
    QSystemTrayIcon, QMenu, QStyle
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QEvent
from PySide6.QtGui import QFont, QAction, QIcon, QCloseEvent

from src.config.config_manager import config
from src.database.supabase_client import SupabaseClient
from src.telegram.telegram_sync import TelegramSync
from src.utils.logger import get_logger, LoggerManager

logger = get_logger(__name__)

# ============================================================================
# CONSTANTS & THEMES
# ============================================================================

DARK_THEME_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #1e1e1e;
    color: #ffffff;
}

QGroupBox {
    border: 1px solid #3e3e42;
    border-radius: 6px;
    margin-top: 12px;
    padding-top: 10px;
    font-weight: bold;
    color: #e0e0e0;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 5px;
    color: #007acc;
}

QPushButton {
    background-color: #0e639c; /* Blue accent */
    color: white;
    border: none;
    padding: 8px 16px;
    border-radius: 4px;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #1177bb;
}
QPushButton:pressed {
    background-color: #094771;
}
QPushButton:disabled {
    background-color: #3e3e42;
    color: #888888;
}

QTextEdit {
    background-color: #252526;
    border: 1px solid #3e3e42;
    border-radius: 4px;
    color: #d4d4d4;
    padding: 5px;
}

QLabel {
    color: #cccccc;
}
QLabel#status_label {
    color: #007acc;
    font-weight: bold;
}
"""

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
    
    sync_complete = Signal(object)  # SyncStatistics
    sync_error = Signal(str)
    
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
            # ВАЖНО: Клиент Telethon привязан к loop, в котором был создан.
            # Если мы в новом потоке с новым loop, мы должны пересоздать клиента.
            # Сбрасываем старый клиент, чтобы connect() создал новый в текущем loop.
            if self.sync.client:
                # Пытаемся отключиться корректно, если это возможно, но скорее всего loop уже мертв
                # поэтому просто зануляем
                self.sync.client = None
                self.sync._is_authorized = False # Сбрасываем флаг, проверим заново

            debug_print("Connecting to Telegram in worker thread...", "DEBUG")
            # connect() создаст нового клиента и авторизуется (используя сессию)
            loop.run_until_complete(self.sync.connect())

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
            try:
                # Отключаемся перед закрытием loop
                if self.sync.client:
                    loop.run_until_complete(self.sync.disconnect())
                    self.sync.client = None
            except:
                pass
            loop.close()
            debug_print("Sync worker finished", "DEBUG")


def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)

VERSION = "1.1"

class TelegramTestApp(QMainWindow):
    """Тестовое приложение для Telegram интеграции."""
    
    def __init__(self):
        super().__init__()
        self.sync = None
        self.supabase_client = None
        self.sync_worker = None
        
        # Таймер для периодической синхронизации (30 минут)
        self.search_timer = QTimer(self)
        self.search_timer.setInterval(30 * 60 * 1000) # 30 min
        self.search_timer.timeout.connect(self.sync_messages_action)
        
        self.setup_ui()
        self.setup_tray() # Настройка трея
        self.init_clients()
        
        # Apply Dark Theme
        self.setStyleSheet(DARK_THEME_STYLESHEET)
        
        # Auto-connect after launch
        QTimer.singleShot(1000, self.connect_to_telegram)

    def setup_ui(self):
        """Настраивает UI."""
        self.setWindowTitle(f"TelePerformbot {VERSION} Start")
        self.setMinimumSize(600, 500)
        
        # Центральный виджет
        central = QWidget()
        self.setCentralWidget(central)
        
        layout = QVBoxLayout()
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # Заголовок
        title = QLabel("📱 Telegram Integration")
        title_font = QFont("Segoe UI", 16, QFont.Weight.Bold)
        title.setFont(title_font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        
        # Группа статуса и управления
        sync_group = QGroupBox("Управление")
        sync_layout = QVBoxLayout()
        
        # Верхняя панель: Чат + Настройки
        header_layout = QHBoxLayout()
        
        chat_label = QLabel(f"📢 Чат: Becauseflatsucks")
        chat_label.setStyleSheet("font-size: 13px; font-weight: bold; color: #007acc;")
        header_layout.addWidget(chat_label)
        
        header_layout.addStretch()
        
        # Кнопка настроек (шестеренка)
        self.settings_btn = QPushButton("⚙️")
        self.settings_btn.setFixedSize(30, 30)
        self.settings_btn.setObjectName("settings_btn")
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.setStyleSheet("""
            QPushButton#settings_btn {
                background-color: transparent;
                border: none;
                font-size: 18px;
                color: #cccccc;
            }
            QPushButton#settings_btn:hover {
                background-color: #3e3e42;
                border-radius: 15px;
                color: white;
            }
            QPushButton#settings_btn:pressed {
                background-color: #2d2d30;
            }
        """)
        self.settings_btn.clicked.connect(self.show_settings_menu)
        header_layout.addWidget(self.settings_btn)
        
        sync_layout.addLayout(header_layout)
        
        # Статус
        self.sync_status = QLabel("Ожидание запуска...")
        self.sync_status.setStyleSheet("font-size: 12px; color: #888; margin-top: 5px;")
        sync_layout.addWidget(self.sync_status)
        
        # Progress (скрытый по умолчанию или просто статус)
        # Можно добавить маленький лоадер, если нужно
        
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
        self.log_text.setMaximumHeight(150)
        log_layout.addWidget(self.log_text)
        
        log_group.setLayout(log_layout)
        layout.addWidget(log_group)
        
        layout.addStretch()
        
        central.setLayout(layout)

    def show_settings_menu(self):
        """Показывает меню настроек."""
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #252526;
                color: #cccccc;
                border: 1px solid #3e3e42;
            }
            QMenu::item {
                padding: 6px 20px;
            }
            QMenu::item:selected {
                background-color: #094771;
                color: white;
            }
        """)
        
        connect_action = QAction("🔄 Подключиться к Telegram", self)
        connect_action.triggered.connect(self.connect_telegram)
        menu.addAction(connect_action)
        
        sync_action = QAction("📥 Синхронизировать сейчас", self)
        sync_action.triggered.connect(self.sync_messages)
        menu.addAction(sync_action)
        
        menu.addSeparator()
        
        quit_action = QAction("🚪 Выход", self)
        quit_action.triggered.connect(self._quit_app)
        menu.addAction(quit_action)
        
        # Показываем меню под кнопкой
        pos = self.settings_btn.mapToGlobal(self.settings_btn.rect().bottomRight())
        menu.exec(pos)
    
    def setup_tray(self):
        """Настройка системного трея."""
        self.tray_icon = QSystemTrayIcon(self)
        
        # Установка иконки
        icon_path = resource_path("assets/icon.jpg")
        if os.path.exists(icon_path):
            icon = QIcon(icon_path)
            self.tray_icon.setIcon(icon)
            self.setWindowIcon(icon)
        else:
            # Fallback на стандартную
            style = QApplication.style()
            icon = style.standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
            self.tray_icon.setIcon(icon)
        
        show_action = QAction("Открыть", self)
        show_action.triggered.connect(self.show)
        
        sync_action = QAction("Синхронизировать сейчас", self)
        sync_action.triggered.connect(self.sync_messages_action)
        
        quit_action = QAction("Выход", self)
        quit_action.triggered.connect(self._quit_app)
        
        tray_menu = QMenu()
        tray_menu.addAction(show_action)
        tray_menu.addAction(sync_action)
        tray_menu.addSeparator()
        tray_menu.addAction(quit_action)
        
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self.on_tray_icon_activated)
        self.tray_icon.show()

    def _quit_app(self):
        """Принудительный выход из приложения."""
        self.force_quit = True
        QApplication.instance().quit()

    def changeEvent(self, event: QEvent):
        """Обработка изменений состояния окна (сворачивание)."""
        if event.type() == QEvent.Type.WindowStateChange:
            if self.windowState() & Qt.WindowState.WindowMinimized:
                # Если окно свернуто, скрываем его из панели задач
                # Используем таймер чтобы дать событию завершиться
                QTimer.singleShot(0, self.hide)
        
        super().changeEvent(event)

    def closeEvent(self, event: QCloseEvent):
        """Сворачивание в трей при закрытии."""
        # Если флаг force_quit не установлен, просто прячем окно
        if not getattr(self, 'force_quit', False):
            event.ignore()
            self.hide()
            self.tray_icon.showMessage(
                "Telegram Classifier",
                "Приложение свернуто в трей",
                QSystemTrayIcon.MessageIcon.Information,
                2000
            )
        else:
            # Реальный выход
            event.accept()

    def on_tray_icon_activated(self, reason):
        """Обработка клика по иконке трея."""
        # Реагируем на одиночный клик (Trigger) или двойной (DoubleClick)
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick or \
           reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible():
                self.hide()
            else:
                self.show()
                self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized | Qt.WindowState.WindowActive)
                self.activateWindow()

    def connect_to_telegram(self):
        """Обертка для авто-запуска подключения."""
        self.log("Автоматическое подключение...")
        self.connect_telegram()
        
    def sync_messages_action(self):
        """Обертка для запуска синхронизации по таймеру."""
        if self.sync_worker and self.sync_worker.isRunning():
            return
        
        if "Авторизован" in self.sync_status.text():
            self.log("Автоматическая синхронизация запущена")
            self.sync_messages()

    def apply_style(self):
        """Deprecated."""
        pass
    
    def init_clients(self):
        """Инициализирует клиенты."""
        debug_print("Initializing clients...", "INFO")
        
        try:
            # Определяем путь к конфигу
            config_name = "config.example.json"
            config_path = config_name
            
            # Если файла нет рядом, пробуем найти его в ресурсах (внутри exe)
            if not os.path.exists(config_path):
                res_path = resource_path(config_name)
                if os.path.exists(res_path):
                    config_path = res_path
            
            debug_print(f"Loading configuration from {config_path}", "DEBUG")
            config.load(config_path)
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
        self.sync_status.setText("Подключение...")
        
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
            debug_print("Running async connect...", "DEBUG")
            loop.run_until_complete(self.sync.connect())
            
            if self.sync.is_authorized:
                debug_print("Already authorized!", "SUCCESS")
                self.sync_status.setText("✅ Авторизован и подключен")
                self.sync_status.setStyleSheet("font-size: 12px; color: #107c10;")
                self.log("✅ Успешное подключение к Telegram!")
                
                # Запускаем периодическую проверку и немедленную синхронизацию
                self.search_timer.start()
                QTimer.singleShot(500, self.sync_messages_action)
            else:
                debug_print("Authorization required", "WARNING")
                self.sync_status.setText("⚠️ Требуется авторизация")
                self.sync_status.setStyleSheet("font-size: 12px; color: #ff8c00;")
                self.log("⚠️ Требуется авторизация в Telegram...")
                
                # Принудительно отключаемся и сбрасываем клиент, так как он привязан к текущему loop
                debug_print("Resetting client for auth dialog...", "DEBUG")
                loop.run_until_complete(self.sync.disconnect())
                self.sync.client = None
                
                # Если не авторизован, открываем диалог авторизации
                debug_print("Authorization required - opening dialog", "WARNING")
                
                from src.telegram.auth_dialog import TelegramAuthDialog
                
                auth_dialog = TelegramAuthDialog(self.sync, self)
                if auth_dialog.exec():
                    # Auth successful
                    self.sync_status.setText("✅ Авторизован и подключен")
                    self.sync_status.setStyleSheet("font-size: 12px; color: #107c10;")
                    self.log("✅ Авторизация выполнена успешно!")
                    
                    # Запускаем периодическую проверку и немедленную синхронизацию
                    self.search_timer.start()
                    QTimer.singleShot(500, self.sync_messages_action)
                else:
                    self.sync_status.setText("❌ Авторизация отменена")
                    self.sync_status.setStyleSheet("font-size: 12px; color: #e81123;")
                    self.log("❌ Авторизация отменена пользователем")
            
            loop.close()
            
        except Exception as e:
            error_msg = f"❌ Ошибка подключения: {e}"
            self.log(error_msg)
            logger.error(f"Connection failed: {e}")
            debug_print(f"Connection error: {e}", "ERROR")
            self.sync_status.setText("❌ Ошибка подключения")
            self.sync_status.setStyleSheet("font-size: 12px; color: #e81123;")
            
            if DEBUG_MODE:
                debug_print("Full traceback:", "ERROR")
                traceback.print_exc()
    
    def sync_messages(self):
        """Синхронизирует сообщения."""
        debug_print("Starting message sync...", "INFO")
        self.sync_status.setText("⏳ Синхронизация...")
        self.log("▶️ Начало синхронизации...")
        
        # ВАЖНО: Отключаем основной клиент и освобождаем SQLite
        if self.sync.client:
            debug_print("Releasing client resources...", "DEBUG")
            
            # 1. Пытаемся отключиться штатно (может упасть из-за loop)
            try:
                loop = asyncio.new_event_loop() 
                asyncio.set_event_loop(loop)
                loop.run_until_complete(self.sync.disconnect())
                loop.close()
            except Exception as e:
                debug_print(f"Standard disconnect failed (expected): {e}", "WARNING")
            
            # 2. ПРИНУДИТЕЛЬНО закрываем соединение с SQLite
            # Telethon не всегда закрывает файл, если loop умер.
            try:
                if hasattr(self.sync.client, 'session'):
                    session = self.sync.client.session
                    # Проверяем internal атрибут соединения sqlite3
                    # В разных версиях может называться по-разному, проверяем _conn
                    if hasattr(session, '_conn') and session._conn:
                        debug_print("Force closing SQLite connection...", "WARNING")
                        session._conn.close()
                        session._conn = None
                    
                    # Также пробуем вызвать close() если есть
                    if hasattr(session, 'close'):
                         session.close()
            except Exception as e:
                debug_print(f"Error force closing SQLite: {e}", "ERROR")

            self.sync.client = None
            self.sync._is_authorized = False
            debug_print("Client resources released", "SUCCESS")

        # Запускаем worker
        debug_print("Creating sync worker... (limit=None)", "DEBUG")
        
        # Даем время на освобождение ресурсов SQLite (важно)
        import time
        time.sleep(1.0)
        
        self.sync_worker = SyncWorker(self.sync, "Becauseflatsucks", None) # None = all messages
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
        
        self.sync_btn2.setEnabled(True)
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
        
        self.sync_btn2.setEnabled(True)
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
                f"📊 Всего сообщений: {stats.get('total_messages', 0)}\n"
                f"--------------------------\n"
                f"📝 Текстовых: {stats.get('text_count', 0)}\n"
                f"🖼️ Картинки: {stats.get('photo_count', 0)}\n"
                f"📄 Документы: {stats.get('document_count', 0)}\n"
                f"🎤 Голосовые: {stats.get('audio_count', 0)}\n"
                f"🔗 Ссылки: {stats.get('link_count', 0)}\n"
                f"🎥 Видео: {stats.get('video_count', 0)}\n"
                f"--------------------------\n"
                f"✅ Задач найдено: {stats.get('total_tasks', 0)}"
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
    



def main():
    """Точка входа приложения."""
    global DEBUG_MODE
    
    # Парсим аргументы командной строки
    parser = argparse.ArgumentParser(
        description="Telegram Message Classifier - Test Application (PySide6)"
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
        debug_print("DEBUG MODE ENABLED (PySide6 Version)", "SUCCESS")
        debug_print("=" * 60, "DEBUG")
        print("\n🐛 Debug mode activated!")
        print("📋 All operations will be logged to console\n")
    else:
        LoggerManager.set_level('INFO')
    
    debug_print("Starting Telegram Message Classifier Test App (PySide6)...", "INFO")
    
    try:
        app = QApplication(sys.argv)
        app.setQuitOnLastWindowClosed(False)
        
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
