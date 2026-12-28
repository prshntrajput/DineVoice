"""Finds out what a file really is. Its name and its Content-Type can lie."""


def audio_type(content: bytes) -> str | None:
    """The real type of WebM, OGG, WAV, and MP4 or M4A. None for everything else.

    This only stops wrong files early. FFmpeg finds broken ones later, in the worker.
    """
    if content.startswith(b"\x1a\x45\xdf\xa3"):
        return "audio/webm"
    if content.startswith(b"OggS"):
        return "audio/ogg"
    if content.startswith(b"RIFF") and content[8:12] == b"WAVE":
        return "audio/wav"
    if content[4:8] == b"ftyp":
        return "audio/mp4"
    return None
