from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class MediaItem:
    file_id: str
    unique_id: str
    filename: str
    mime_type: str
    kind: str  # photo / video / document


@dataclass
class SaveRequest:
    user_id: int
    disk_alias: Optional[str]
    path: Optional[str]
    datetime_override: Optional[datetime]
