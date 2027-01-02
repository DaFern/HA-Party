"""One short-lived, revocable local fetch for Music Assistant announcements."""

import asyncio
import math
import secrets
import time
import wave
from base64 import b64decode
from datetime import timedelta
from io import BytesIO
from struct import pack
from urllib.parse import parse_qs, urlsplit

import mutagen
from aiohttp import web
from homeassistant.components.http import KEY_HASS, KEY_HASS_USER, HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.helpers.network import get_url

from .const import DOMAIN


def unpack(clip):
    """Measure the actual private recording, never trust a client duration."""
    raw = b64decode(clip["data"], validate=True)
    seconds = mutagen.File(BytesIO(raw)).info.length
    if not 0 < seconds <= 50:
        raise ValueError("Use a recording of at most 50 seconds.")
    return raw, clip["mime"], seconds


def chime():
    """A gentle one-second level check with a smooth attack and decay."""
    data = BytesIO()
    with wave.open(data, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        stream.writeframes(b"".join(
            pack("<h", int(6000 * math.sin(math.tau * 660 * i / 16000)
                           * math.sin(math.pi * i / 16000) ** 2))
            for i in range(16000)
        ))
    return data.getvalue(), "audio/wav", 1


class AudioView(HomeAssistantView):
    """HA verifies the content-user signature before this narrower live check."""

    name = "api:ha_party:clip"
    url = "/api/ha_party/audio/{clip}"
    requires_auth = True

    async def head(self, request, clip):
        return await self.get(request, clip)

    async def get(self, request, clip):
        host = request.app[KEY_HASS].data.get(DOMAIN)
        job = host and host.music.active
        user = request[KEY_HASS_USER]
        if (not job or not user.system_generated or not user.is_active
                or clip != job.key or request.query.get("authSig") != job.signature
                or time.monotonic() >= job.expires or not job.valid()):
            raise web.HTTPNotFound
        if request.method == "GET" and not job.fetched.is_set():
            job.start = time.monotonic()
            job.fetched.set()
        return web.Response(body=job.raw, content_type=job.mime,
                            headers={"Cache-Control": "private, no-store"})


class Fetch:
    def __init__(self, hass, audio, valid):
        self.raw, self.mime, self.seconds = audio
        self.valid = valid
        self.fetched = asyncio.Event()
        self.key = secrets.token_hex(16) + {
            "audio/wav": ".wav", "audio/mpeg": ".mp3", "audio/ogg": ".ogg",
        }[self.mime]
        self.expires = time.monotonic() + 45
        path = async_sign_path(hass, AudioView.url.format(clip=self.key),
                               timedelta(seconds=45), use_content_user=True)
        self.signature = parse_qs(urlsplit(path).query)["authSig"][0]
        self.url = get_url(hass, allow_external=False, allow_cloud=False) + path

    async def send(self, client, player_id):
        # Use the integration's existing authenticated client. A group gets ONE
        # command. A scalar volume override would flatten all of its members.
        async with asyncio.timeout(self.seconds + 15):
            await client.players.play_announcement(player_id, self.url, pre_announce=False)
            await asyncio.wait_for(self.fetched.wait(), 8)
            # Native endpoints can acknowledge before finishing playback.
            await asyncio.sleep(max(0, self.start + self.seconds + 0.5 - time.monotonic()))
