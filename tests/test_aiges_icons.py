import asyncio
import io
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from zipfile import ZipFile
import discord
from PIL import Image

import aiges_icons as art
import temp_voice_store as store
from temp_voice_panel import RoomPanel
from cogs.help_center import SECTIONS


def test_pack_coverage():
    keys = art.manifest()
    assert len(keys) == 120
    assert all("help_"+key in keys for key in SECTIONS)
    assert all("room_"+key in keys for key in store.BUTTONS)
    with ZipFile(art.PACK) as z:
        images = [n for n in z.namelist() if n.endswith((".png",".gif")) and n.startswith("icons/")]
        assert len(images) == len(keys)
        for path in images:
            data = z.read(path)
            assert len(data) < 256 * 1024
            with Image.open(io.BytesIO(data)) as im:
                assert im.size == (128,128)
                if path.endswith(".gif"):
                    assert im.n_frames > 1
                im.verify()
    layout = tuple(store.DEFAULTS["buttons"])
    assert art.guide(layout) != art.guide(layout[::-1])
    assert art.guide(layout).startswith(bytes.fromhex("ffd8"))


def test_application_emoji_install_and_live_views(monkeypatch):
    async def run():
        items = [discord.PartialEmoji(name="aiges_help_server", id=111111111111111111)]
        async def upload(name, image):
            assert name.startswith("aiges_") and image
            items.append(discord.PartialEmoji(name=name, id=111111111111111111+len(items)))
            return items[-1]
        bot = NS(fetch_application_emojis=AsyncMock(return_value=items),
                 create_application_emoji=AsyncMock(side_effect=upload))
        assert await art.sync(bot)
        assert await art.sync(bot)
        assert bot.create_application_emoji.await_count == 119
        assert len(art.help_set()) == 25
        assert art.help_set({"help_server":"room_lock"})["server"] == str(art.icons["room_lock"])
        view = RoomPanel(NS(), {"buttons":["lock", "rename"]}, guild=NS(emojis=[]))
        assert view.children[0].emoji.id == art.icons["room_lock"].id
        assert view.children[1].custom_id == "prime:tv:rename"
        from aigon.panel import Panel
        assert Panel().browse.emoji.id == art.icons["shop_browse"].id
        from cogs.profile import ProfileCardView
        assert ProfileCardView(1,2).weekly.emoji.id == art.icons["rank_level"].id
        bot.fetch_application_emojis.side_effect = OSError()
        assert not await art.sync(bot)
        assert len(art.icons) == 120

    monkeypatch.setenv("AIGES_INSTALL_ICONS", "1")
    monkeypatch.setattr(art,"icons",{})
    monkeypatch.setattr(art,"legacy",{})
    monkeypatch.setattr(art,"status","")
    monkeypatch.setattr(asyncio,"sleep",AsyncMock())
    asyncio.run(run())


def test_voice_guide_attachment_and_text_fallback():
    from cogs.temp_voice import TempVoice
    async def run():
        cfg = dict(store.DEFAULTS, buttons=["rename","lock"], banner_url="https://example.com/voice.png")
        guild = NS(id=11, me=NS())
        cog = TempVoice(NS())
        for allowed in (True, False):
            channel = NS(permissions_for=lambda member: NS(attach_files=allowed))
            cards, files, streams = await cog.panel_message_assets(guild, cfg, channel=channel)
            try:
                assert cards[0].image.url == cfg["banner_url"]
                if allowed:
                    assert cards[1].image.url == "attachment://aiges-voice-guide.jpg"
                    assert files[0].filename == "aiges-voice-guide.jpg"
                    assert streams[0].getvalue() == art.guide(tuple(cfg["buttons"]))
                else:
                    assert not files and "قفل" in cards[0].description
            finally:
                cog.close_panel_files(files, streams)
    asyncio.run(run())
