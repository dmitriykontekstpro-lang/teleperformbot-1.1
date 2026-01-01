-- Миграция для объединения всех данных в таблицу telegram_messages
-- Дата: 2025-01-01
-- Описание: Добавляет поля classifications и extracted_tasks типа JSONB в таблицу telegram_messages

ALTER TABLE telegram_messages 
ADD COLUMN IF NOT EXISTS classifications JSONB DEFAULT '[]'::jsonb,
ADD COLUMN IF NOT EXISTS extracted_tasks JSONB DEFAULT '[]'::jsonb;

-- Создаем индексы для быстрого поиска внутри JSONB (опционально)
CREATE INDEX IF NOT EXISTS idx_messages_classifications ON telegram_messages USING GIN (classifications);
CREATE INDEX IF NOT EXISTS idx_messages_tasks ON telegram_messages USING GIN (extracted_tasks);
