"""
Классификатор сообщений с использованием OpenAI API.

Обеспечивает различные типы классификации:
- Тип сообщения
- Тональность
- Приоритет
- Обнаружение задач
- Извлечение сущностей
"""

import json
import time
import asyncio
from typing import List, Dict, Any, Optional
from uuid import UUID

from openai import OpenAI, OpenAIError, RateLimitError, APITimeoutError

from ..utils.logger import get_logger
from ..utils.exceptions import (
    OpenAIError as CustomOpenAIError,
    OpenAIAuthenticationError,
    OpenAIRateLimitError,
    ClassificationTimeoutError
)
from ..database.models import (
    MessageClassification,
    TelegramMessage,
    SenderRole
)
from .prompts import AIPrompts

logger = get_logger(__name__)


class OpenAIClassifier:
    """Классификатор на основе OpenAI GPT."""
    
    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        temperature: float = 0.3,
        max_retries: int = 3
    ):
        """
        Инициализирует классификатор OpenAI.
        
        Args:
            api_key: API ключ OpenAI
            model: Модель для использования
            temperature: Температура генерации (0.0-1.0)
            max_retries: Максимальное количество повторных попыток
        """
        try:
            self.client = OpenAI(api_key=api_key)
            self.model = model
            self.temperature = temperature
            self.max_retries = max_retries
            
            logger.info(f"OpenAI classifier initialized with model: {model}")
            
        except Exception as e:
            logger.error(f"Failed to initialize OpenAI client: {e}")
            raise OpenAIAuthenticationError()
    
    def _make_request(
        self,
        messages: List[Dict[str, str]],
        retry_count: int = 0
    ) -> str:
        """
        Выполняет запрос к OpenAI API с retry логикой.
        
        Args:
            messages: Массив сообщений для API
            retry_count: Текущий счетчик попыток
            
        Returns:
            str: Ответ от API
            
        Raises:
            OpenAIRateLimitError: Если превышен лимит запросов
            ClassificationTimeoutError: Если запрос превысил таймаут
        """
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                response_format={"type": "json_object"},
                timeout=30.0
            )
            
            content = response.choices[0].message.content
            logger.debug(f"OpenAI response received: {len(content)} characters")
            
            return content
            
        except RateLimitError as e:
            logger.warning(f"OpenAI rate limit exceeded: {e}")
            
            if retry_count < self.max_retries:
                wait_time = (2 ** retry_count) * 2  # Exponential backoff
                logger.info(f"Retrying in {wait_time} seconds...")
                time.sleep(wait_time)
                return self._make_request(messages, retry_count + 1)
            
            raise OpenAIRateLimitError()
            
        except APITimeoutError as e:
            logger.error(f"OpenAI request timed out: {e}")
            raise ClassificationTimeoutError(30)
            
        except OpenAIError as e:
            logger.error(f"OpenAI API error: {e}")
            raise CustomOpenAIError(str(e))
    
    def _parse_json_response(self, response: str) -> Dict[str, Any]:
        """
        Парсит JSON ответ от OpenAI.
        
        Args:
            response: Строка с JSON ответом
            
        Returns:
            Dict[str, Any]: Распарсенный ответ
        """
        try:
            return json.loads(response)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse OpenAI response: {e}")
            logger.debug(f"Response content: {response}")
            return {}
    
    # ========================================================================
    # Публичные методы классификации
    # ========================================================================
    
    def classify_message_type(
        self,
        message: TelegramMessage
    ) -> Optional[MessageClassification]:
        """
        Классифицирует тип сообщения.
        
        Args:
            message: Сообщение для классификации
            
        Returns:
            Optional[MessageClassification]: Результат классификации
        """
        if not message.content:
            logger.warning("Cannot classify message without content")
            return None
        
        try:
            logger.info(f"Classifying message type for message {message.id}")
            
            prompt = AIPrompts.get_message_type_prompt(
                message.content,
                message.sender_role.value
            )
            
            response = self._make_request(prompt)
            result = self._parse_json_response(response)
            
            if not result:
                return None
            
            return MessageClassification(
                message_id=message.id,
                classification_type="message_type",
                classification_result=result.get("type", "ДРУГОЕ"),
                confidence=result.get("confidence", 0.0),
                metadata={"reasoning": result.get("reasoning", "")},
                model_name=self.model
            )
            
        except Exception as e:
            logger.error(f"Failed to classify message type: {e}")
            return None
    
    def analyze_sentiment(
        self,
        message: TelegramMessage
    ) -> Optional[MessageClassification]:
        """Анализирует тональность сообщения."""
        if not message.content:
            return None
        
        try:
            logger.info(f"Analyzing sentiment for message {message.id}")
            
            prompt = AIPrompts.get_sentiment_prompt(message.content)
            response = self._make_request(prompt)
            result = self._parse_json_response(response)
            
            if not result:
                return None
            
            return MessageClassification(
                message_id=message.id,
                classification_type="sentiment",
                classification_result=result.get("sentiment", "НЕЙТРАЛЬНАЯ"),
                confidence=result.get("confidence", 0.0),
                metadata={"key_phrases": result.get("key_phrases", [])},
                model_name=self.model
            )
            
        except Exception as e:
            logger.error(f"Failed to analyze sentiment: {e}")
            return None
    
    def detect_priority(
        self,
        message: TelegramMessage
    ) -> Optional[MessageClassification]:
        """Определяет приоритет сообщения."""
        if not message.content:
            return None
        
        try:
            logger.info(f"Detecting priority for message {message.id}")
            
            prompt = AIPrompts.get_priority_prompt(
                message.content,
                message.sender_role.value
            )
            
            response = self._make_request(prompt)
            result = self._parse_json_response(response)
            
            if not result:
                return None
            
            return MessageClassification(
                message_id=message.id,
                classification_type="priority",
                classification_result=result.get("priority", "средний"),
                confidence=result.get("urgency_score", 5) / 10.0,
                metadata={
                    "urgency_score": result.get("urgency_score", 5),
                    "importance_score": result.get("importance_score", 5),
                    "reasoning": result.get("reasoning", "")
                },
                model_name=self.model
            )
            
        except Exception as e:
            logger.error(f"Failed to detect priority: {e}")
            return None
    
    def extract_task(
        self,
        message: TelegramMessage
    ) -> Optional[Dict[str, Any]]:
        """
        Извлекает задачу из сообщения.
        
        Returns:
            Optional[Dict]: Данные задачи или None
        """
        if not message.content:
            return None
        
        try:
            logger.info(f"Extracting task from message {message.id}")
            
            prompt = AIPrompts.get_task_extraction_prompt(
                message.content,
                message.sender_role.value
            )
            
            response = self._make_request(prompt)
            result = self._parse_json_response(response)
            
            if not result or not result.get("has_task", False):
                logger.debug(f"No task found in message {message.id}")
                return None
            
            return {
                "message_id": message.id,
                "task_text": result.get("task_text", ""),
                "priority": result.get("priority", "средний"),
                "deadline": result.get("deadline"),
                "assigned_to": result.get("assigned_to"),
                "confidence": result.get("confidence", 0.0)
            }
            
        except Exception as e:
            logger.error(f"Failed to extract task: {e}")
            return None
    
    def comprehensive_analysis(
        self,
        message: TelegramMessage
    ) -> Dict[str, Any]:
        """
        Выполняет комплексный анализ сообщения.
        
        Returns:
            Dict[str, Any]: Полный результат анализа
        """
        if not message.content:
            logger.warning("Cannot analyze message without content")
            return {"error": "No content"}
        
        try:
            logger.info(f"Performing comprehensive analysis for message {message.id}")
            
            prompt = AIPrompts.get_comprehensive_prompt(
                message.content,
                message.sender_role.value
            )
            
            response = self._make_request(prompt)
            result = self._parse_json_response(response)
            
            if not result:
                return {"error": "Failed to parse response"}
            
            # Создаем классификации
            classifications = []
            
            # Тип сообщения
            if "message_type" in result:
                classifications.append(MessageClassification(
                    message_id=message.id,
                    classification_type="message_type",
                    classification_result=result["message_type"],
                    confidence=result.get("confidence", 0.0),
                    model_name=self.model
                ))
            
            # Тональность
            if "sentiment" in result:
                classifications.append(MessageClassification(
                    message_id=message.id,
                    classification_type="sentiment",
                    classification_result=result["sentiment"],
                    confidence=result.get("confidence", 0.0),
                    model_name=self.model
                ))
            
            # Приоритет
            if "priority" in result:
                classifications.append(MessageClassification(
                    message_id=message.id,
                    classification_type="priority",
                    classification_result=result["priority"],
                    confidence=result.get("confidence", 0.0),
                    model_name=self.model
                ))
            
            return {
                "classifications": classifications,
                "task_details": result.get("task_details"),
                "entities": result.get("entities", {}),
                "requires_response": result.get("requires_response", False),
                "summary": result.get("summary", "")
            }
            
        except Exception as e:
            logger.error(f"Failed to perform comprehensive analysis: {e}")
            return {"error": str(e)}
    
    def classify_batch(
        self,
        messages: List[TelegramMessage],
        classification_types: List[str] = None
    ) -> List[MessageClassification]:
        """
        Классифицирует несколько сообщений.
        
        Args:
            messages: Список сообщений
            classification_types: Типы классификации или None для всех
            
        Returns:
            List[MessageClassification]: Результаты классификации
        """
        if classification_types is None:
            classification_types = ["message_type", "sentiment", "priority"]
        
        all_classifications = []
        
        for message in messages:
            logger.info(f"Processing message {message.telegram_message_id}")
            
            if "message_type" in classification_types:
                result = self.classify_message_type(message)
                if result:
                    all_classifications.append(result)
            
            if "sentiment" in classification_types:
                result = self.analyze_sentiment(message)
                if result:
                    all_classifications.append(result)
            
            if "priority" in classification_types:
                result = self.detect_priority(message)
                if result:
                    all_classifications.append(result)
            
            # Небольшая задержка между запросами
            time.sleep(0.5)
        
        logger.info(f"Completed batch classification: {len(all_classifications)} results")
        return all_classifications
