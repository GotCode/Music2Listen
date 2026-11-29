"""Minimal ID3v2.3 reader/writer (no dependencies), enough for Music2Listen's needs:
read frames, drop frames (e.g. COMM), add frames (APIC cover art, WOAS source URL).

Only ID3v2.3 tags without unsynchronisation/extended header are rewritten - exactly what
FFmpeg writes for Music2Listen. Anything else is left untouched.
"""
from __future__ import annotations

import os
import struct
from pathlib import Path


class ID3Error(Exception):
    pass


def _syncsafe(b: bytes) -> int:
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def _to_syncsafe(n: int) -> bytes:
    return bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F])


def read_frames(data: bytes) -> tuple[int, list[tuple[str, bytes, bytes]], int]:
    """Return (major_version, [(frame_id, flags, body)], end_of_tag) for an ID3v2.3/2.4 tag."""
    if len(data) < 10 or data[:3] != b"ID3":
        raise ID3Error("no ID3v2 tag")
    major, flags = data[3], data[5]
    if major not in (3, 4):
        raise ID3Error(f"unsupported ID3v2.{major}")
    if flags & 0x80:
        raise ID3Error("unsynchronised tag")
    end = 10 + _syncsafe(data[6:10])
    pos = 10
    if flags & 0x40:                                   # extended header
        size = struct.unpack(">I", data[10:14])[0]
        pos += (size if major == 4 else size + 4)
    frames = []
    while pos + 10 <= end:
        fid = data[pos:pos + 4]
        if fid == b"\x00\x00\x00\x00" or not fid.isalnum():
            break                                      # padding
        raw = data[pos + 4:pos + 8]
        size = _syncsafe(raw) if major == 4 else struct.unpack(">I", raw)[0]
        fflags = data[pos + 8:pos + 10]
        body = data[pos + 10:pos + 10 + size]
        if len(body) != size:
            raise ID3Error("truncated frame")
        frames.append((fid.decode("latin-1"), fflags, body))
        pos += 10 + size
    return major, frames, end


def text_of(body: bytes) -> str:
    """Decode a text frame body (T***)."""
    if not body:
        return ""
    enc, raw = body[0], body[1:]
    codec = {0: "latin-1", 1: "utf-16", 2: "utf-16-be", 3: "utf-8"}.get(enc, "latin-1")
    return raw.decode(codec, "replace").rstrip("\x00")


def txxx_description(body: bytes) -> str:
    """Description of a TXXX (user text) frame, e.g. 'comment' as written by FFmpeg."""
    if not body:
        return ""
    enc, raw = body[0], body[1:]
    if enc in (1, 2):                                   # UTF-16: 2-byte terminator, aligned
        for k in range(0, len(raw) - 1, 2):
            if raw[k:k + 2] == b"\x00\x00":
                return raw[:k].decode("utf-16" if enc == 1 else "utf-16-be", "replace")
        return raw.decode("utf-16", "replace")
    return raw.split(b"\x00", 1)[0].decode("utf-8" if enc == 3 else "latin-1", "replace")


def is_comment_frame(fid: str, body: bytes) -> bool:
    """COMM frames, and FFmpeg's TXXX 'comment' frames."""
    return fid == "COMM" or (fid == "TXXX" and txxx_description(body).strip().lower() == "comment")


def url_of(body: bytes) -> str:
    return body.split(b"\x00", 1)[0].decode("latin-1", "replace")


def apic_body(jpeg: bytes) -> bytes:
    """APIC frame body: front cover, JPEG."""
    return b"\x00" + b"image/jpeg\x00" + b"\x03" + b"Cover\x00" + jpeg


def uslt_body(text: str, lang: bytes = b"eng") -> bytes:
    """USLT (unsynchronised lyrics) frame body, UTF-16 so any language works."""
    return b"\x01" + lang + "".encode("utf-16") + b"\x00\x00" + text.encode("utf-16")


def txxx_value(body: bytes) -> str:
    """Value part of a TXXX frame."""
    enc, raw = body[0], body[1:]
    if enc in (1, 2):
        for k in range(0, len(raw) - 1, 2):
            if raw[k:k + 2] == b"\x00\x00":
                return raw[k + 2:].decode("utf-16" if enc == 1 else "utf-16-be", "replace").rstrip("\x00")
        return ""
    parts = raw.split(b"\x00", 1)
    return parts[1].decode("utf-8" if enc == 3 else "latin-1", "replace").rstrip("\x00") if len(parts) > 1 else ""


def is_ffmpeg_lyrics(fid: str, body: bytes) -> bool:
    """FFmpeg writes '-metadata lyrics=' into a TXXX frame named USLT, which players ignore."""
    return fid == "TXXX" and txxx_description(body).strip().upper() in ("USLT", "LYRICS")


def text_body(text: str) -> bytes:
    """Text frame body (T***), UTF-16 so any language works."""
    return b"\x01" + text.encode("utf-16")


def woas_body(url: str) -> bytes:
    return url.encode("latin-1", "replace")


def build_tag(frames: list[tuple[str, bytes, bytes]], padding: int = 1024) -> bytes:
    out = bytearray()
    for fid, fflags, body in frames:
        out += fid.encode("latin-1") + struct.pack(">I", len(body)) + (fflags or b"\x00\x00") + body
    out += b"\x00" * padding
    return b"ID3\x03\x00\x00" + _to_syncsafe(len(out)) + bytes(out)


def update_file(path: Path, remove: set[str] = frozenset(), add: list[tuple[str, bytes]] = (),
                drop=None) -> bool:
    """Rewrite the ID3v2.3 tag of an MP3: drop frames in `remove`, then add `add`.

    `drop(fid, body) -> bool` removes matching frames too.
    Writes a new file beside the original and swaps it in, so a failure never leaves a
    half-written song (the new file inherits the folder's normal permissions).
    Returns True if the file changed.
    """
    path = Path(path)
    data = path.read_bytes()
    major, frames, end = read_frames(data)
    if major != 3:
        raise ID3Error("only ID3v2.3 is rewritten")
    kept = [f for f in frames if f[0] not in remove and not (drop and drop(f[0], f[2]))]
    add_ids = {fid for fid, _ in add}
    kept = [f for f in kept if f[0] not in add_ids]          # replace same-id frames
    kept += [(fid, b"\x00\x00", body) for fid, body in add]
    if kept == frames:
        return False
    new = build_tag(kept) + data[end:]
    tmp = path.with_name(path.name + ".m2l-tmp")
    tmp.write_bytes(new)
    try:
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
    return True


def frame_map(path: Path) -> dict[str, list[bytes]]:
    """{frame_id: [bodies]} for a file's ID3v2 tag (reads only the tag)."""
    with open(path, "rb") as fh:
        head = fh.read(10)
        if len(head) < 10 or head[:3] != b"ID3":
            raise ID3Error("no ID3v2 tag")
        rest = fh.read(_syncsafe(head[6:10]))
    _, frames, _ = read_frames(head + rest)
    out: dict[str, list[bytes]] = {}
    for fid, _, body in frames:
        out.setdefault(fid, []).append(body)
    return out
