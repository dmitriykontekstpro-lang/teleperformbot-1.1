"""
Анализатор содержимого Telegram сообщений.

Определяет тип содержимого сообщения и извлекает метаданные.
"""

import re
from typing import List, Dict, Any, Optional
from datetime import datetime

from telethon.tl.types import (
    Message,
    MessageMediaPhoto,
    MessageMediaDocument,
    MessageMediaWebPage,
    MessageMediaContact,
    MessageMediaGeo,
    MessageMediaVenue,
    MessageMediaPoll,
    DocumentAttributeFilename,
    DocumentAttributeVideo,
    DocumentAttributeAudio,
    DocumentAttributeSticker
)

from ..utils.logger import get_logger
from ..utils.validators import URLValidator
from ..database.models import ContentType

logger = get_logger(__name__)


class ContentAnalyzer:
    """Анализатор содержимого Telegram сообщений."""
    
    @staticmethod
    def analyze_message(message: Message) -> Dict[str, Any]:
        """
        Анализирует сообщение и определяет его тип и метаданные.
        
        Args:
            message: Telegram сообщение
            
        Returns:
            Dict с типом содержимого и метаданными
        """
        result = {
            'content_type': ContentType.TEXT,
            'data_types': [],
            'extracted_urls': [],
            'document_metadata': None
        }
        
        # Анализ медиа-контента
        if message.media:
            result.update(ContentAnalyzer._analyze_media(message))
        
        # Анализ текстового контента
        if message.message:
            result.update(ContentAnalyzer._analyze_text(message.message))
        
        # Проверка на цитату (reply)
        if message.reply_to:
            if ContentType.QUOTE.value not in result['data_types']:
                result['data_types'].append(ContentType.QUOTE.value)
        
        # Проверка на пересылку
        if message.fwd_from:
            result['is_forwarded'] = True
            result['forwarded_data'] = ContentAnalyzer._extract_forward_info(message)
        else:
            result['is_forwarded'] = False
            result['forwarded_data'] = None
        
        logger.debug(f"Message analysis: type={result['content_type']}, data_types={result['data_types']}")
        
        return result
    
    @staticmethod
    def _analyze_media(message: Message) -> Dict[str, Any]:
        """Анализирует медиа-контент сообщения."""
        result = {}
        media = message.media
        
        if isinstance(media, MessageMediaPhoto):
            result['content_type'] = ContentType.PHOTO
            result['data_types'] = [ContentType.PHOTO.value]
            logger.debug("Detected photo")
            
        elif isinstance(media, MessageMediaDocument):
            doc_result = ContentAnalyzer._analyze_document(media.document)
            result.update(doc_result)
            
        elif isinstance(media, MessageMediaWebPage):
            result['content_type'] = ContentType.LINK
            result['data_types'] = [ContentType.LINK.value]
            if media.webpage.url:
                result['extracted_urls'] = [media.webpage.url]
            logger.debug("Detected webpage")
            
        elif isinstance(media, (MessageMediaContact, MessageMediaGeo, 
                               MessageMediaVenue, MessageMediaPoll)):
            result['content_type'] = ContentType.OTHER
            result['data_types'] = [ContentType.OTHER.value]
            logger.debug(f"Detected other media type: {type(media).__name__}")
        
        return result
    
    @staticmethod
    def _analyze_document(document) -> Dict[str, Any]:
        """Анализирует документ."""
        result = {
            'content_type': ContentType.DOCUMENT,
            'data_types': [],
            'document_metadata': {}
        }
        
        if not document:
            return result
        
        # Базовые метаданные документа
        result['document_metadata'] = {
            'file_size': document.size,
            'mime_type': document.mime_type,
            'date': document.date.isoformat() if document.date else None
        }
        
        # Анализ атрибутов документа
        for attr in document.attributes:
            if isinstance(attr, DocumentAttributeFilename):
                result['document_metadata']['filename'] = attr.file_name
                
            elif isinstance(attr, DocumentAttributeVideo):
                result['content_type'] = ContentType.VIDEO
                result['data_types'].append(ContentType.VIDEO.value)
                result['document_metadata'].update({
                    'duration': attr.duration,
                    'width': attr.w,
                    'height': attr.h
                })
                logger.debug("Detected video")
                
            elif isinstance(attr, DocumentAttributeAudio):
                result['content_type'] = ContentType.AUDIO
                result['data_types'].append(ContentType.AUDIO.value)
                result['document_metadata'].update({
                    'duration': attr.duration,
                    'title': attr.title,
                    'performer': attr.performer
                })
                logger.debug("Detected audio")
                
            elif isinstance(attr, DocumentAttributeSticker):
                result['content_type'] = ContentType.STICKER
                result['data_types'].append(ContentType.STICKER.value)
                logger.debug("Detected sticker")
        
        # Если тип не определен, остается DOCUMENT
        if not result['data_types']:
            result['data_types'].append(ContentType.DOCUMENT.value)
        
        return result
    
    @staticmethod
    def _analyze_text(text: str) -> Dict[str, Any]:
        """Анализирует текстовое содержимое."""
        result = {
            'extracted_urls': []
        }
        
        if not text:
            return result
        
        # Извлечение URL
        urls = URLValidator.extract_urls(text)
        if urls:
            result['extracted_urls'] = urls
            # Если есть URL, добавляем тип LINK
            if 'data_types' not in result:
                result['data_types'] = []
            result['data_types'].append(ContentType.LINK.value)
            logger.debug(f"Extracted {len(urls)} URLs from text")
        
        return result
    
    @staticmethod
    def _extract_forward_info(message: Message) -> Dict[str, Any]:
        """Извлекает информацию о пересылке."""
        fwd = message.fwd_from
        
        info = {
            'forwarded_date': fwd.date.isoformat() if fwd.date else None
        }
        
        # Информация об исходном отправителе
        if fwd.from_id:
            # Может быть User или Channel
            if hasattr(fwd.from_id, 'user_id'):
                info['forwarded_from_id'] = fwd.from_id.user_id
            elif hasattr(fwd.from_id, 'channel_id'):
                info['forwarded_from_id'] = fwd.from_id.channel_id
        
        # Имя отправителя (если доступно)
        if fwd.from_name:
            info['forwarded_from_name'] = fwd.from_name
        
        logger.debug(f"Extracted forward info: {info}")
        
        return info
    
    @staticmethod
    def extract_sender_info(message: Message) -> Dict[str, Any]:
        """
        Извлекает информацию об отправителе.
        
        Args:
            message: Telegram сообщение
            
        Returns:
            Dict с информацией об отправителе
        """
        sender = message.sender
        
        if not sender:
            return {
                'sender_id': 0,
                'sender_username': None,
                'sender_first_name': None,
                'sender_last_name': None
            }
        
        return {
            'sender_id': sender.id,
            'sender_username': getattr(sender, 'username', None),
            'sender_first_name': getattr(sender, 'first_name', None),
            'sender_last_name': getattr(sender, 'last_name', None)
        }
    
    @staticmethod
    def merge_data_types(data_types: List[str]) -> List[str]:
        """
        Объединяет и дедуплицирует типы данных.
        
        Args:
            data_types: Список типов данных
            
        Returns:
            Уникальный список типов
        """
        # Удаляем дубликаты, сохраняя порядок
        seen = set()
        result = []
        for dt in data_types:
            if dt not in seen:
                seen.add(dt)
                result.append(dt)
        
        return result
