"""Traducción al español sin límites: Argos Translate (local) y MyMemory de respaldo."""

import asyncio
import logging
import re

import aiohttp

log = logging.getLogger("traductor")

# ---------------------------------------------------------------- traducción
# Trozos que nunca se traducen: menciones, canales, emojis, enlaces, marcas de
# formato de Discord y viñetas al principio de línea.
PROTECTED = re.compile(
    r"(<@[!&]?\d+>|<#\d+>|<a?:\w+:\d+>|<t:\d+(?::\w)?>|<https?://[^>\s]+>"
    r"|https?://\S+|\*\*|__|~~|`[^`]*`|^\s*(?:[-*•]|\d+[.)])\s+|^#{1,3}\s+)",
    re.MULTILINE,
)
CYRILLIC = re.compile(r"[\u0400-\u04FF]")
LETTER = re.compile(r"[^\W\d_]", re.UNICODE)

_argos_cache: dict = {}


def _argos(text: str, src: str, dst: str) -> str:
    import argostranslate.translate as at

    key = (src, dst)
    if key not in _argos_cache:
        tr = at.get_translation_from_codes(src, dst)
        if tr is None:
            raise RuntimeError(f"No hay modelo Argos {src}->{dst}")
        _argos_cache[key] = tr
    return _argos_cache[key].translate(text)


async def _mymemory(session: aiohttp.ClientSession, text: str, src: str, dst: str) -> str:
    out = []
    # MyMemory admite ~500 bytes por petición: se trocea por frases.
    chunks, cur = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if len((cur + " " + sentence).encode()) > 450 and cur:
            chunks.append(cur)
            cur = sentence
        else:
            cur = (cur + " " + sentence).strip()
    if cur:
        chunks.append(cur)
    for chunk in chunks:
        params = {"q": chunk, "langpair": f"{src}|{dst}"}
        async with session.get("https://api.mymemory.translated.net/get", params=params, timeout=30) as r:
            data = await r.json(content_type=None)
        if int(data.get("responseStatus", 0)) != 200:
            raise RuntimeError(f"MyMemory: {data.get('responseDetails')}")
        out.append(data["responseData"]["translatedText"])
    return " ".join(out)


async def translate_piece(session, text: str, dst: str) -> str:
    if not LETTER.search(text):
        return text
    src = "ru" if CYRILLIC.search(text) else "en"
    lead = text[: len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()):]
    core = text.strip()
    loop = asyncio.get_running_loop()
    try:
        result = await loop.run_in_executor(None, _argos, core, src, dst)
    except Exception as exc:  # modelo ausente o error interno
        log.warning("Argos falló (%s); uso MyMemory", exc)
        result = await _mymemory(session, core, src, dst)
    return lead + result + trail


async def translate_message(session, text: str, dst: str) -> str:
    lines_out = []
    for line in text.split("\n"):
        parts = PROTECTED.split(line)
        out = []
        for i, part in enumerate(parts):
            if i % 2 == 1 or not part:  # trozo protegido
                out.append(part)
            else:
                out.append(await translate_piece(session, part, dst))
        lines_out.append("".join(out))
    return "\n".join(lines_out)


def split_for_discord(text: str, limit: int = 1990) -> list[str]:
    msgs, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            msgs.append(line[:limit])
            line = line[limit:]
        if len(cur) + len(line) + 1 > limit:
            msgs.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur.strip():
        msgs.append(cur)
    return msgs
