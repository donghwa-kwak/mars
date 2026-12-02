"""유스케이스가 쓰는 포트 묶음. bootstrap이 채워서 넘긴다."""
from __future__ import annotations

from dataclasses import dataclass

from .ports import (AiAssistant, AiCallLog, ArchiveWriter, BlobStore, Clock, DocumentConverter, Embedder, Events,
                    FeedbackRepository, IdGenerator, ItemRepository, JobQueue, PdfWriter, SearchHistory, SearchIndex,
                    SettingsRepository, Tokenizer)


@dataclass
class Ports:
    items: ItemRepository
    blobs: BlobStore
    converter: DocumentConverter
    ai: AiAssistant
    embedder: Embedder
    tokenizer: Tokenizer
    index: SearchIndex
    jobs: JobQueue
    events: Events
    settings: SettingsRepository
    feedback: FeedbackRepository
    ai_log: AiCallLog
    archive: ArchiveWriter
    clock: Clock
    ids: IdGenerator
    history: SearchHistory
    pdf: PdfWriter

    def changed(self, item_id: str | None = None) -> None:
        self.events.publish("item.changed" if item_id else "items.changed", {"id": item_id} if item_id else {})
