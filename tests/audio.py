"""Build tiny silent audio files in memory, so the repository doesn't need to store any."""

import struct
from pathlib import Path

import mediafile


def _atom(name: bytes, *parts: bytes) -> bytes:
    body = b"".join(parts)
    return struct.pack(">I4s", 8 + len(body), name) + body


def silent_mp3(seconds: float) -> bytes:
    """MPEG-1 layer III frames at 128 kbps / 44.1 kHz; each is 417 bytes and lasts 1152 samples."""
    frame = b"\xff\xfb\x90\x00" + bytes(413)
    return frame * max(1, round(seconds * 44100 / 1152))


def silent_m4b(seconds: float) -> bytes:
    """The smallest MP4 container that tagging libraries accept. It has no samples, so it isn't playable."""
    rate = 44100
    duration = round(seconds * rate)
    mvhd = _atom(b"mvhd", struct.pack(">IIIII", 0, 0, 0, rate, duration), bytes(80))
    mdhd = _atom(b"mdhd", struct.pack(">IIIIIHH", 0, 0, 0, rate, duration, 0x55C4, 0))
    hdlr = _atom(b"hdlr", bytes(8), b"soun", bytes(13))
    mp4a = _atom(b"mp4a", bytes(6), struct.pack(">HIIHHHHI", 1, 0, 0, 2, 16, 0, 0, rate << 16), _atom(b"free"))
    stsd = _atom(b"stsd", struct.pack(">II", 0, 1), mp4a)
    trak = _atom(b"trak", _atom(b"mdia", mdhd, hdlr, _atom(b"minf", _atom(b"stbl", stsd))))
    return _atom(b"ftyp", b"M4B \x00\x00\x00\x00M4B mp42") + _atom(b"moov", mvhd, trak) + _atom(b"mdat")


BUILDERS = {"mp3": silent_mp3, "m4b": silent_m4b}


def write_audio(path: Path, *, seconds: float = 1, **tags) -> Path:
    """Write a silent file whose format is chosen by the path's extension, then tag it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(BUILDERS[path.suffix[1:]](seconds))
    media = mediafile.MediaFile(path)
    media.update(tags)
    media.save()
    return path
