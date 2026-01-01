$exe = "C:\Users\Дмитрий\.gemini\antigravity\playground\telegram-classifier\dist\TelePerformbot 1.1 Debug.exe"
$dir = "C:\Users\Дмитрий\.gemini\antigravity\playground\telegram-classifier\dist"
$taskName = "TelePerformbot 1.1 Debug"
$user = "Дмитрий"

Write-Host "Создание задачи автозагрузки для: $taskName" -ForegroundColor Cyan

# Создание действия
$action = New-ScheduledTaskAction -Execute $exe -WorkingDirectory $dir

# Создание триггера (при входе в систему)
$trigger = New-ScheduledTaskTrigger -AtLogOn

# Создание принципала (запуск от имени пользователя, но с наивысшими правами)
$principal = New-ScheduledTaskPrincipal -UserId $user -RunLevel Highest

# Регистрация задачи
try {
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Force
    Write-Host "✅ УСПЕШНО! Задача создана." -ForegroundColor Green
    Write-Host "Приложение запустится автоматически при следующем входе в Windows."
} catch {
    Write-Host "❌ ОШИБКА: $($_.Exception.Message)" -ForegroundColor Red
}

Write-Host "Нажмите Enter для выхода..."
Read-Host
