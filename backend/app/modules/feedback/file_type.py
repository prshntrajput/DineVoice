"""Finds out what a file really is. Its name and its Content-Type can lie."""


def is_audio(content: bytes) -> bool:
    """True for WebM, OGG, WAV, and MP4 or M4A.

    This only stops wrong files early. FFmpeg finds broken ones later, in the worker.
    """
    webm = content.startswith(b"\x1a\x45\xdf\xa3")
    ogg = content.startswith(b"OggS")
    wav = content.startswith(b"RIFF") and content[8:12] == b"WAVE"
    mp4 = content[4:8] == b"ftyp"
    return webm or ogg or wav or mp4
