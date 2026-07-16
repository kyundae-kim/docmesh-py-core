from __future__ import annotations


def exception_reason_code(exc: BaseException) -> str:
    """Convert an exception class name to the existing snake-case reason code."""
    name = exc.__class__.__name__
    characters: list[str] = []
    for index, char in enumerate(name):
        if char.isupper() and index > 0:
            characters.append("_")
        characters.append(char.lower())
    return "".join(characters) or "error"
