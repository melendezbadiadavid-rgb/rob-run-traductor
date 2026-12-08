"""Rob Run Traductor: bot de Discord que traduce al español, gratis y en local.

Lee los mensajes que llegan a un canal de origen (por ejemplo #feed-ingles, donde
publica MonitoRSS), los traduce con Argos Translate (sin internet ni límites) y
los publica en el canal de destino (#noticias-steam). Si Argos falla, usa
MyMemory como respaldo. Al arrancar, traduce lo que llegó mientras estaba apagado.
"""

import asyncio
import json
import logging
import os
import re
import sys
from pathlib import Path

import aiohttp
import discord

BASE = Path(__file__).resolve().parent
CONFIG_FILE = BASE / "config.json"
STATE_FILE = BASE / "estado.json"
ENV_FILE = BASE / ".env"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(BASE / "bot.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("traductor")
for _noisy in ("argostranslate", "argostranslate.utils", "stanza", "discord.client"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)


# ---------------------------------------------------------------- configuración
def load_token() -> str:
    token = os.environ.get("DISCORD_TOKEN", "").strip()
    if not token and ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("DISCORD_TOKEN="):
                token = line.split("=", 1)[1].strip().strip('"')
    if not token:
        sys.exit("Falta el token. Ejecuta configurar.bat y pega el token del bot.")
    return token


CONFIG = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
# Cada enlace: {"origen": id_canal, "destino": id_canal, "idioma": "es"}
LINKS = {int(l["origen"]): l for l in CONFIG["enlaces"]}
CATCHUP_LIMIT = int(CONFIG.get("recuperar_max", 25))


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


from traduccion import split_for_discord, translate_message  # noqa: E402


# ---------------------------------------------------------------- bot
intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)
state = load_state()
lock = asyncio.Lock()
http: aiohttp.ClientSession | None = None


async def handle(message: discord.Message) -> None:
    link = LINKS.get(message.channel.id)
    if link is None or message.author.id == client.user.id:
        return
    async with lock:
        last = int(state.get(str(message.channel.id), 0))
        if message.id <= last:
            return
        text = message.content.strip()
        if text:
            dest = client.get_channel(int(link["destino"])) or await client.fetch_channel(int(link["destino"]))
            translated = await translate_message(http, text, link.get("idioma", "es"))
            for part in split_for_discord(translated):
                await dest.send(
                    part,
                    allowed_mentions=discord.AllowedMentions(everyone=False, users=False, roles=True),
                )
            log.info("Traducido mensaje %s de #%s -> #%s", message.id, message.channel, dest)
        state[str(message.channel.id)] = str(message.id)
        save_state(state)


@client.event
async def on_ready():
    global http
    if http is None:
        http = aiohttp.ClientSession()
    log.info("Conectado como %s", client.user)
    # Recuperar lo que llegó mientras el bot estaba apagado.
    for src_id in LINKS:
        channel = client.get_channel(src_id) or await client.fetch_channel(src_id)
        last = state.get(str(src_id))
        if last is None:
            # Primera vez: no traducir el historial antiguo, empezar desde ahora.
            if channel.last_message_id:
                state[str(src_id)] = str(channel.last_message_id)
                save_state(state)
            log.info("Primer arranque en #%s: empiezo desde el último mensaje", channel)
            continue
        pending = [m async for m in channel.history(after=discord.Object(int(last)), oldest_first=True, limit=CATCHUP_LIMIT)]
        if pending:
            log.info("Recuperando %d mensajes pendientes de #%s", len(pending), channel)
        for m in pending:
            try:
                await handle(m)
            except Exception:
                log.exception("Error traduciendo el mensaje %s", m.id)


@client.event
async def on_message(message: discord.Message):
    try:
        await handle(message)
    except Exception:
        log.exception("Error traduciendo el mensaje %s", message.id)


if __name__ == "__main__":
    client.run(load_token(), log_handler=None)
