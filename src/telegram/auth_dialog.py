"""
GUI диалог авторизации в Telegram.

Стилизован под Windows 11 с современным дизайном.
"""

import asyncio
import traceback
from typing import Optional, Callable
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QProgressBar, QMessageBox, QGroupBox
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QSize
from PySide6.QtGui import QFont, QIcon, QPixmap, QImage
import qrcode
from io import BytesIO

from ..utils.logger import get_logger
from ..telegram.telegram_sync import TelegramSync
from ..utils.exceptions import TelegramAuthenticationError

logger = get_logger(__name__)


class AuthWorker(QThread):
    """Worker thread для асинхронных операций Telegram."""
    
    # Сигналы
    code_sent = Signal(str)  # phone_code_hash
    auth_success = Signal()
    auth_error = Signal(str)
    needs_password = Signal()
    
    def __init__(self, sync: TelegramSync, operation: str, **kwargs):
        """
        Инициализирует worker.
        
        Args:
            sync: TelegramSync instance
            operation: Тип операции ('connect', 'send_code', 'sign_in', 'sign_in_password')
            **kwargs: Параметры для операции
        """
        super().__init__()
        self.sync = sync
        self.operation = operation
        self.operation = operation
        self.kwargs = kwargs
        self.result = None
        self.qr_login = None
    
    def run(self):
        """Выполняет операцию в отдельном потоке."""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        try:
            # Всегда обеспечиваем подключение в текущем loop
            if not self.sync.client or not self.sync.client.is_connected():
                loop.run_until_complete(self.sync.connect())

            if self.operation == 'connect':
                # Уже подключились выше
                self.auth_success.emit()
                
            elif self.operation == 'send_code':
                phone = self.kwargs['phone']
                phone_code_hash = loop.run_until_complete(
                    self.sync.send_code_request(phone, force_sms=True)
                )
                self.code_sent.emit(phone_code_hash)
                
            elif self.operation == 'sign_in':
                loop.run_until_complete(
                    self.sync.sign_in(
                        self.kwargs['phone'],
                        self.kwargs['code'],
                        self.kwargs['phone_code_hash']
                    )
                )
                self.auth_success.emit()
                
            elif self.operation == 'qr_login':
                self.qr_login = loop.run_until_complete(self.sync.start_qr_login())
                # Return the URL immediately to display it
                self.code_sent.emit(self.qr_login.url)
                
                # Wait for login completion
                logger.info("Waiting for QR scan...")
                user = loop.run_until_complete(self.qr_login.wait())
                logger.info(f"QR Login successful: {user}")
                self.auth_success.emit()
                
            elif self.operation == 'sign_in_password':
                loop.run_until_complete(
                    self.sync.sign_in_with_password(self.kwargs['password'])
                )
                self.auth_success.emit()
                
        except TelegramAuthenticationError as e:
            if "2FA password required" in str(e):
                self.needs_password.emit()
            else:
                self.auth_error.emit(str(e))
        except asyncio.TimeoutError:
            logger.error("QR Login timed out")
            self.auth_error.emit("Время действия QR-кода истекло. Попробуйте снова.")
        except Exception as e:
            logger.error(f"Auth worker error: {e}\n{traceback.format_exc()}")
            self.auth_error.emit(str(e) or "Произошла неизвестная ошибка при авторизации")
        finally:
            # Важно: отключаемся и сбрасываем клиент, чтобы не блокировать loop
            # Если операция была connect и успешна - мы не должны отключаться?
            # Нет, для GUI приложения мы должны отпустить loop.
            # Но если мы disconnect, то сессия сохранится? Да.
            # Главное, чтобы self.sync.client не остался привязанным к мертвому loop
            try:
                if self.sync.client:
                    loop.run_until_complete(self.sync.disconnect())
                    self.sync.client = None
            except:
                pass
            loop.close()



class TelegramAuthDialog(QDialog):
    """Диалог авторизации в Telegram в стиле Windows 11."""
    
    def __init__(
        self,
        sync: TelegramSync,
        parent=None,
        on_success: Optional[Callable] = None
    ):
        """
        Инициализирует диалог авторизации.
        
        Args:
            sync: TelegramSync instance
            parent: Родительский виджет
            on_success: Callback при успешной авторизации
        """
        super().__init__(parent)
        self.sync = sync
        self.on_success_callback = on_success
        self.phone_code_hash = None
        self.phone = None
        
        self.setup_ui()
        self.apply_win11_style()
        
        logger.info("TelegramAuthDialog initialized")
    
    def setup_ui(self):
        """Настраивает UI диалога."""
        self.setWindowTitle("Авторизация в Telegram")
        self.setMinimumWidth(450)
        self.setMinimumHeight(600)
        self.setModal(True)
        
        # Основной layout
        main_layout = QVBoxLayout()
        main_layout.setSpacing(20)
        main_layout.setContentsMargins(30, 30, 30, 30)
        
        # Заголовок
        title_label = QLabel("🔐 Вход в Telegram")
        title_font = QFont("Segoe UI", 18, QFont.Weight.Bold)
        title_label.setFont(title_font)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(title_label)
        
        # Описание
        desc_label = QLabel(
            "Для синхронизации сообщений необходимо\n"
            "авторизоваться в Telegram"
        )
        desc_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc_label.setStyleSheet("color: #666; font-size: 12px;")
        main_layout.addWidget(desc_label)
        
        main_layout.addSpacing(10)
        
        # === Шаг 1: Номер телефона ===
        self.phone_group = QGroupBox("Шаг 1: Номер телефона")
        phone_layout = QVBoxLayout()
        phone_layout.setSpacing(10)
        
        phone_hint = QLabel("Введите номер телефона (с кодом страны)")
        phone_hint.setStyleSheet("color: #888; font-size: 11px;")
        phone_layout.addWidget(phone_hint)
        
        self.phone_input = QLineEdit()
        self.phone_input.setPlaceholderText("+7...")
        self.phone_input.setText("+77022699663")
        self.phone_input.setFixedHeight(40)
        phone_layout.addWidget(self.phone_input)
        
        self.send_code_btn = QPushButton("Отправить код")
        self.send_code_btn.setFixedHeight(40)
        self.send_code_btn.clicked.connect(self.send_code)
        phone_layout.addWidget(self.send_code_btn)
        
        self.phone_group.setLayout(phone_layout)
        self.phone_group.setLayout(phone_layout)
        main_layout.addWidget(self.phone_group)
        
        # === Альтернатива: QR код ===
        self.qr_btn = QPushButton("Войти через QR-код")
        self.qr_btn.clicked.connect(self.show_qr_login)
        main_layout.addWidget(self.qr_btn)
        
        self.qr_group = QGroupBox("Вход по QR-коду")
        self.qr_group.setVisible(False)
        qr_layout = QVBoxLayout()
        
        self.qr_label = QLabel("Сканируйте QR-код для входа")
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setMinimumSize(250, 250)
        self.qr_label.setStyleSheet("background-color: white; border: 1px solid #ccc;")
        qr_layout.addWidget(self.qr_label)
        
        self.qr_group.setLayout(qr_layout)
        main_layout.addWidget(self.qr_group)

        # === Шаг 2: Код подтверждения ===
        self.code_group = QGroupBox("Шаг 2: Код подтверждения")
        self.code_group.setEnabled(False)
        code_layout = QVBoxLayout()
        code_layout.setSpacing(10)
        
        code_hint = QLabel("Введите код из Telegram")
        code_hint.setStyleSheet("color: #888; font-size: 11px;")
        code_layout.addWidget(code_hint)
        
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("12345")
        self.code_input.setFixedHeight(40)
        code_layout.addWidget(self.code_input)
        
        buttons_layout = QHBoxLayout()
        buttons_layout.setSpacing(10)
        
        self.verify_btn = QPushButton("Подтвердить")
        self.verify_btn.setFixedHeight(40)
        self.verify_btn.clicked.connect(self.verify_code)
        buttons_layout.addWidget(self.verify_btn)

        self.resend_code_btn = QPushButton("Отправить код повторно")
        self.resend_code_btn.setFixedHeight(40)
        self.resend_code_btn.setStyleSheet("background-color: #666; color: white;")
        self.resend_code_btn.clicked.connect(self.resend_code)
        buttons_layout.addWidget(self.resend_code_btn)
        
        code_layout.addLayout(buttons_layout)
        
        self.code_group.setLayout(code_layout)
        main_layout.addWidget(self.code_group)
        
        # === Шаг 3: 2FA пароль (скрыт по умолчанию) ===
        self.password_group = QGroupBox("Шаг 3: Двухфакторная аутентификация")
        self.password_group.setVisible(False)
        password_layout = QVBoxLayout()
        password_layout.setSpacing(10)
        
        password_hint = QLabel("Введите пароль двухфакторной аутентификации")
        password_hint.setStyleSheet("color: #888; font-size: 11px;")
        password_layout.addWidget(password_hint)
        
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Пароль")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setFixedHeight(40)
        password_layout.addWidget(self.password_input)
        
        self.password_btn = QPushButton("Войти")
        self.password_btn.setFixedHeight(40)
        self.password_btn.clicked.connect(self.verify_password)
        password_layout.addWidget(self.password_btn)
        
        self.password_group.setLayout(password_layout)
        main_layout.addWidget(self.password_group)
        
        # Progress bar
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)  # Indeterminate mode
        self.progress.setVisible(False)
        self.progress.setFixedHeight(5)
        main_layout.addWidget(self.progress)
        
        # Статус
        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        main_layout.addWidget(self.status_label)
        
        main_layout.addStretch()
        
        # Кнопка отмены
        cancel_btn = QPushButton("Отмена")
        cancel_btn.setFixedHeight(40)
        cancel_btn.clicked.connect(self.reject)
        main_layout.addWidget(cancel_btn)
        
        self.setLayout(main_layout)
    
    def apply_win11_style(self):
        """Применяет стиль Windows 11."""
        self.setStyleSheet("""
            QDialog {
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
            
            QLineEdit {
                background-color: white;
                border: 2px solid #e0e0e0;
                border-radius: 6px;
                padding: 8px 12px;
                font-size: 14px;
            }
            
            QLineEdit:focus {
                border: 2px solid #0078d4;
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
            
            QProgressBar {
                border: none;
                background-color: #e0e0e0;
                border-radius: 2px;
            }
            
            QProgressBar::chunk {
                background-color: #0078d4;
                border-radius: 2px;
            }
        """)
    
    def send_code(self):
        """Отправляет запрос кода подтверждения."""
        phone = self.phone_input.text().strip()
        
        if not phone:
            self.show_error("Введите номер телефона")
            return
        
        if not phone.startswith('+'):
            self.show_error("Номер должен начинаться с + (например, +7...)")
            return
        
        self.phone = phone
        self.set_loading(True, "Отправка кода...")
        
        # Запускаем в worker thread
        self.worker = AuthWorker(self.sync, 'send_code', phone=phone)
        self.worker.code_sent.connect(self.on_code_sent)
        self.worker.auth_error.connect(self.on_error)
        self.worker.start()
    
    def on_code_sent(self, phone_code_hash: str):
        """Обработчик успешной отправки кода."""
        self.phone_code_hash = phone_code_hash
        self.set_loading(False)
        
        self.phone_group.setEnabled(False)
        self.code_group.setEnabled(True)
        
        self.set_status("✅ Код отправлен! Проверьте Telegram", "success")
        self.code_input.setFocus()
        
        logger.info("Verification code sent successfully")

    def resend_code(self):
        """Повторно отправляет код."""
        self.send_code_btn.click()
    
    def verify_code(self):
        """Проверяет код подтверждения."""
        code = self.code_input.text().strip()
        
        if not code:
            self.show_error("Введите код подтверждения")
            return
        
        if not self.phone or not self.phone_code_hash:
            self.show_error("Сначала отправьте код")
            return
        
        self.set_loading(True, "Проверка кода...")
        
        self.worker = AuthWorker(
            self.sync, 'sign_in',
            phone=self.phone,
            code=code,
            phone_code_hash=self.phone_code_hash
        )
        self.worker.auth_success.connect(self.on_auth_success)
        self.worker.needs_password.connect(self.on_needs_password)
        self.worker.auth_error.connect(self.on_error)
        self.worker.start()
    
    def on_needs_password(self):
        """Обработчик требования 2FA пароля."""
        self.set_loading(False)
        self.code_group.setEnabled(False)
        self.password_group.setVisible(True)
        self.set_status("🔒 Требуется пароль 2FA", "warning")
        self.password_input.setFocus()
        
        logger.info("2FA password required")
    
    def verify_password(self):
        """Проверяет 2FA пароль."""
        password = self.password_input.text()
        
        if not password:
            self.show_error("Введите пароль")
            return
        
        self.set_loading(True, "Проверка пароля...")
        
        self.worker = AuthWorker(
            self.sync, 'sign_in_password',
            password=password
        )
        self.worker.auth_success.connect(self.on_auth_success)
        self.worker.auth_error.connect(self.on_error)
        self.worker.start()
    
    def on_auth_success(self):
        """Обработчик успешной авторизации."""
        self.set_loading(False)
        self.set_status("✅ Авторизация успешна!", "success")
        
        logger.info("Telegram authorization successful")
        
        # Небольшая задержка перед закрытием
        QTimer.singleShot(1000, self.on_success)
    
    def on_success(self):
        """Вызывается при успешной авторизации."""
        if self.on_success_callback:
            self.on_success_callback()
        self.accept()
    
    def on_error(self, error: str):
        """Обработчик ошибки авторизации."""
        self.set_loading(False)
        self.show_error(error)
        logger.error(f"Auth error: {error}")
    
    def set_loading(self, loading: bool, message: str = ""):
        """Устанавливает состояние загрузки."""
        self.progress.setVisible(loading)
        self.send_code_btn.setEnabled(not loading)
        self.verify_btn.setEnabled(not loading)
        self.password_btn.setEnabled(not loading)
        
        if message:
            self.set_status(message, "info")
    
    def set_status(self, message: str, status_type: str = "info"):
        """Устанавливает статусное сообщение."""
        colors = {
            "info": "#0078d4",
            "success": "#107c10",
            "warning": "#ff8c00",
            "error": "#e81123"
        }
        
        color = colors.get(status_type, colors["info"])
        self.status_label.setStyleSheet(f"color: {color}; font-size: 13px;")
        self.status_label.setText(message)
    
    def show_error(self, message: str):
        """Показывает сообщение об ошибке."""
        self.set_status(f"❌ {message}", "error")
        QMessageBox.warning(self, "Ошибка", message)
    
    def closeEvent(self, event):
        """Обработчик закрытия диалога."""
        # Останавливаем worker если он запущен
        if hasattr(self, 'worker') and self.worker.isRunning():
            self.worker.terminate()
            self.worker.wait()
        
        event.accept()

    def show_qr_login(self):
        """Переключает на вход по QR-коду."""
        self.phone_group.setVisible(False)
        self.qr_btn.setVisible(False)
        self.code_group.setVisible(False)  # Скрываем группу ввода кода, она не нужна для QR
        self.qr_group.setVisible(True)
        self.set_loading(True, "Генерация QR-кода...")
        
        self.worker = AuthWorker(self.sync, 'qr_login')
        self.worker.code_sent.connect(self.on_qr_generated)
        self.worker.auth_success.connect(self.on_auth_success)
        self.worker.auth_error.connect(self.on_error)
        self.worker.start()

    def on_qr_generated(self, url: str):
        """Отображает QR код."""
        self.set_loading(False)
        try:
            # Generate QR image
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=10,
                border=2,  # Уменьшил border
            )
            qr.add_data(url)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            
            # Convert PIL image to QPixmap
            buffer = BytesIO()
            img.save(buffer, format="PNG")
            qimg = QImage.fromData(buffer.getvalue())
            pixmap = QPixmap.fromImage(qimg)
            
            # Масштабируем до 250x250 (размер лейбла)
            self.qr_label.setPixmap(pixmap.scaled(
                250, 250, 
                Qt.AspectRatioMode.KeepAspectRatio, 
                Qt.TransformationMode.SmoothTransformation
            ))
            self.set_status("📸 Отсканируйте код камерой телефона (Настройки -> Устройства)", "info")
            
        except Exception as e:
            self.show_error(f"Ошибка генерации QR: {e}")
