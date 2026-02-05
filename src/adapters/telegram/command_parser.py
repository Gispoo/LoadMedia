import shlex
from dataclasses import dataclass
from typing import Optional


@dataclass
class SaveCommand:
    alias: Optional[str]
    folder: Optional[str]


def parse_save_command(text: str) -> SaveCommand:
    # shlex понимает кавычки: save Dimka "/геш 2026"
    parts = shlex.split(text)
    # parts[0] == "save"
    alias = parts[1] if len(parts) > 1 else None
    folder = parts[2] if len(parts) > 2 else None
    return SaveCommand(alias=alias, folder=folder)
