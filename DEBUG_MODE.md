# 🐛 Debug Режим

## Как использовать

### Обычный запуск
```powershell
python test_telegram_app.py
```

### Debug-режим (подробные логи)
```powershell
python test_telegram_app.py --debug
```

---

## Что показывает debug-режим

### ✅ Все операции в консоли
- Инициализация клиентов
- Загрузка конфигурации
- Подключение к Telegram
- Авторизация
- Синхронизация сообщений
- Обновление статистики

### 📊 Цветной вывод
- 🔵 **[INFO]** - Общая информация (cyan)
- 🟡 **[WARNING]** - Предупреждения (yellow)
- 🔴 **[ERROR]** - Ошибки (red)
- ⚫ **[DEBUG]** - Отладочная информация (gray)
- 🟢 **[SUCCESS]** - Успешные операции (green)

### 🔍 Полный traceback при ошибках
В debug-режиме при любой ошибке выводится:
- Сообщение об ошибке
- Полный stack trace
- Контекст выполнения

---

## Примеры вывода

### Успешная инициализация
```
[INFO] Starting Telegram Message Classifier Test App...
[DEBUG] Qt Application initialized
[INFO] Initializing clients...
[DEBUG] Loading configuration from config.example.json
[SUCCESS] Configuration loaded successfully
[DEBUG] Creating Supabase client: https://hnlogmabzhsrxfgdwopi.supabase.co
[SUCCESS] Supabase client created
[DEBUG] Creating Telegram sync (API ID: 36850600)
[SUCCESS] Telegram sync created
[INFO] Connecting to Telegram...
[DEBUG] Running async connect...
[WARNING] Authorization required
```

### Синхронизация сообщений
```
[INFO] Starting message sync...
[DEBUG] Creating sync worker...
[DEBUG] Sync worker started
[DEBUG] Starting sync worker for chat: Becauseflatsucks, limit: 50
[DEBUG] Calling sync_messages...
[DEBUG] Fetching up to 50 messages from Becauseflatsucks
[SUCCESS] Sync completed: 10 new messages
[SUCCESS] Sync completed - Total: 50, New: 10, Errors: 0, Duration: 2.35s
```

### Ошибка (с traceback)
```
[ERROR] Sync error: Invalid chat identifier
[ERROR] Full traceback:
Traceback (most recent call last):
  File "test_telegram_app.py", line 75, in run
    stats = loop.run_until_complete(
  File "...", line ...
    raise ChatNotFoundError(chat_identifier)
src.utils.exceptions.ChatNotFoundError: Chat not found: InvalidChat
```

---

## Логирование в файлы

Debug-режим также активирует детальное логирование в файлы:

### Файлы логов (в папке `logs/`)
- `application.log` - общий лог всего приложения
- `src_telegram_telegram_sync.log` - логи синхронизации
- `src_database_supabase_client.log` - логи БД
- `src_ai_openai_classifier.log` - логи AI

### Просмотр логов в реальном времени (PowerShell)
```powershell
# Общий лог
Get-Content logs/application.log -Wait -Tail 20

# Логи синхронизации
Get-Content logs/src_telegram_telegram_sync.log -Wait -Tail 20
```

---

## Полезные команды

### Очистка логов
```powershell
Remove-Item logs/*.log
```

### Просмотр только ошибок
```powershell
python test_telegram_app.py --debug 2>&1 | Select-String "ERROR"
```

### Сохранение вывода в файл
```powershell
python test_telegram_app.py --debug > debug_output.txt 2>&1
```

---

## Настройка уровня логирования из кода

Если хотите изменить уровень логирования программно:

```python
from src.utils.logger import LoggerManager

# Установить уровень логирования
LoggerManager.set_level('DEBUG')  # DEBUG, INFO, WARNING, ERROR, CRITICAL

# Или через config.json
{
  "system": {
    "log_level": "DEBUG"  // ← изменить здесь
  }
}
```

---

## Отладка конкретных модулей

Вы можете включить debug только для определенных модулей:

```python
# В начале скрипта
import logging

# Только telegram логи
logging.getLogger('src.telegram').setLevel(logging.DEBUG)

# Только AI логи
logging.getLogger('src.ai').setLevel(logging.DEBUG)
```

---

## Troubleshooting

### Не видно цветного вывода в PowerShell
Попробуйте:
```powershell
# Включить VT100 escape sequences
Set-ItemProperty HKCU:\Console VirtualTerminalLevel -Type DWORD 1
```

Или используйте Windows Terminal вместо PowerShell.

### Логи не создаются
Проверьте права на запись в папку `logs/`:
```powershell
# Создать папку вручную
mkdir logs
```

### Слишком много логов
Уменьшите уровень детализации:
```powershell
# Вместо --debug используйте обычный режим
python test_telegram_app.py
```

---

## 🎯 Когда использовать --debug

✅ **Используйте debug-режим когда:**
- Настраиваете приложение впервые
- Возникают непонятные ошибки
- Нужно понять последовательность операций
- Тестируете новый функционал
- Отправляете отчет об ошибке

❌ **НЕ используйте debug-режим для:**
- Обычной работы приложения
- Production окружения
- Когда не нужны детальные логи
