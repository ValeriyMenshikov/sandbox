"""dm's `Guid.EncodeToReadable` (DM.Services.Core ReadableGuidHelper.cs): the ids in notification metadata."""

import base64
import uuid
from typing import Optional

# fmt: off
_TRANSLITERATION = {
    " ": "-", "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "zh", "з": "z",
    "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s",
    "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "tsh", "ъ": "", "ы": "y",
    "ь": "", "э": "e", "ю": "yu", "я": "ya",
}
# fmt: on
_TRANSLITERATION.update({char: char for char in "abcdefghijklmnopqrstuvwxyz0123456789"})


def encode_to_readable(guid: uuid.UUID, readable_text: Optional[str] = None) -> str:
    # .NET's Guid.ToByteArray() is little-endian in the first three groups
    base64_guid = base64.b64encode(guid.bytes_le).decode().replace("/", "-").replace("+", "_").replace("=", "")
    if not readable_text:
        return base64_guid
    return f"{''.join(_TRANSLITERATION.get(char, '') for char in readable_text.lower())}~{base64_guid}"
