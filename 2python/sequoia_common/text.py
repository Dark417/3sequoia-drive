"""The rule for text fields in the contracts (ProfileInput in user.graphqls; P6: VehicleInput, LocationInput)."""
import re

_FORBIDDEN = re.compile("[\x00-\x1f\x7f-\x9f\ud800-\udfff]")  # control characters, unpaired surrogates


def clean_text(value: str, max_length: int) -> str:
    """Trimmed (spaces only); ValueError when empty, too long or with a character that is not allowed."""
    text = value.strip(" ")
    if not 1 <= len(text) <= max_length or _FORBIDDEN.search(text):
        raise ValueError("text")
    return text
