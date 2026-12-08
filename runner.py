"""Versión para GitHub Actions: se ejecuta cada pocos minutos, traduce lo nuevo y termina.

Uso:
  python runner.py --check   -> solo mira si hay mensajes nuevos (sin dependencias)
  python runner.py           -> traduce y publica los mensajes nuevos
El token se lee de la variable de entorno DISCORD_TOKEN (un Secret de GitHub).
"""

import asyncio
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
CONFIG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
STATE_FILE = BASE / "estado.json"
API = "https://discord.com/api/v10"
LATIDO_DIAS = 25  # cada cuánto se guarda una "señal de vida" para que GitHub no pause la tarea


def token() -> str:
    t = os.environ.get("DISCORD_TOKEN", "").strip()
    if not t:
        sys.exit("Falta el Secret DISCORD_TOKEN en GitHub.")
    return t


def api(method: str, path: str, body=None):
    for _ in range(5):
        req = urllib.request.Request(
            API + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Authorization": f"Bot {token()}",
                "User-Agent": "DiscordBot (https://github.com, 1.0) RobRunTraductor",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
                return json.loads(data) if data else None
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = float(json.loads(e.read() or b"{}").get("retry_after", 2))
                time.sleep(wait + 0.5)
                continue
            raise RuntimeError(f"Discord {method} {path}: {e.code} {e.read()[:300]!r}") from e
    raise RuntimeError("Discord: demasiados reintentos")


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def pending_messages(state: dict, src: str) -> list:
    last = state.get(src)
    if last is None:
        return []
    msgs = api("GET", f"/channels/{src}/messages?after={last}&limit=50") or []
    return sorted(msgs, key=lambda m: int(m["id"]))


def message_text(m: dict) -> str:
    text = (m.get("content") or "").strip()
    if not text:
        parts = []
        for e in m.get("embeds", []):
            if e.get("title"):
                parts.append(f"**{e['title']}**")
            if e.get("description"):
                parts.append(e["description"])
            if e.get("url"):
                parts.append(e["url"])
        text = "\n".join(parts).strip()
    return text


def init_and_heartbeat(state: dict) -> bool:
    """Primer arranque: empezar desde el último mensaje. Devuelve True si cambió el estado."""
    changed = False
    for link in CONFIG["enlaces"]:
        src = str(link["origen"])
        if src not in state:
            ch = api("GET", f"/channels/{src}")
            state[src] = ch.get("last_message_id") or "0"
            print(f"Primer arranque en {src}: empiezo desde {state[src]}")
            changed = True
    today = dt.date.today()
    beat = state.get("latido")
    if not beat or (today - dt.date.fromisoformat(beat)).days >= LATIDO_DIAS:
        state["latido"] = today.isoformat()
        changed = True
    return changed


def check() -> None:
    state = load_state()
    changed = init_and_heartbeat(state)
    if changed:
        save_state(state)
    n = sum(len(pending_messages(state, str(l["origen"]))) for l in CONFIG["enlaces"])
    print(f"Mensajes nuevos: {n}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"pendientes={'true' if n else 'false'}\n")


async def translate_all() -> None:
    import aiohttp

    from traduccion import split_for_discord, translate_message

    state = load_state()
    init_and_heartbeat(state)
    async with aiohttp.ClientSession() as session:
        for link in CONFIG["enlaces"]:
            src, dst = str(link["origen"]), str(link["destino"])
            for m in pending_messages(state, src):
                text = message_text(m)
                if text and not m.get("author", {}).get("id") == os.environ.get("BOT_ID"):
                    translated = await translate_message(session, text, link.get("idioma", "es"))
                    for part in split_for_discord(translated):
                        api("POST", f"/channels/{dst}/messages", {
                            "content": part,
                            "allowed_mentions": {"parse": ["roles"]},
                        })
                    print(f"Traducido {m['id']}")
                state[src] = m["id"]
                save_state(state)
    save_state(state)


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        asyncio.run(translate_all())
