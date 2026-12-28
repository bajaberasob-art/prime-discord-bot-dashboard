import io
import json
import unittest
import zipfile
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import discord
from PIL import Image

import prime_ai_multimodal as mm
from prime_ai import agent_media as am, agent_tools
from prime_ai.errors import AccessDenied, AIChannelDenied, AIProviderUnavailable, AISettingsDisabled


def upload(name, data):
    return NS(filename=name, read=AsyncMock(return_value=data), size=len(data))


def office(entries):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as doc:
        for name, content in entries.items():
            doc.writestr(name, content)
    return data.getvalue()


def image(fmt="PNG"):
    data = io.BytesIO()
    Image.new("RGB", (6, 4), "blue").save(data, format=fmt)
    return upload("ref." + fmt.lower(), data.getvalue())


class TestFiles(unittest.IsolatedAsyncioTestCase):
    async def test_budgets(self):
        large = upload("large.pdf", b"%PDF-")
        large.size = mm.MAX_ATTACHMENT_BYTES + 1
        result = await mm.prepare_inputs(attachments=[large, upload("bad.xlsx", b"oops"),
            upload("bad.ogg", b"text"), upload("bad.pdf", b"text"), image()])
        large.read.assert_not_awaited()
        self.assertEqual(len(result.warnings), 5)
        self.assertFalse(result.parts)

    async def test_xlsx(self):
        data = office({"xl/sharedStrings.xml":"<sst><si><t>البطولات</t></si></sst>",
                       "xl/worksheets/sheet1.xml":'<sheet><c r="A1" t="s"><v>0</v></c>'
                                                '<c r="B1"><v>20</v></c></sheet>'})
        text = mm._extract_text("test.xlsx", data)
        self.assertIn("A1 = البطولات", text)
        self.assertIn("B1 = 20", text)

    async def test_document_order_and_unicode(self):
        data = office({"ppt/slides/slide10.xml":"<s><t>عشرة</t></s>",
                       "ppt/slides/slide2.xml":"<s><t>اثنان</t></s>"})
        result = await mm.prepare_inputs(attachments=[upload("x.pptx", data),
            upload("x.txt", "مرحبا".encode("utf-16")),
            upload("x.docx", office({"word/document.xml":"<doc><t>برايم</t></doc>"}))])
        text = result.parts[0]["text"]
        self.assertLess(text.index("اثنان"), text.index("عشرة"))
        self.assertIn("مرحبا", result.parts[1]["text"])
        self.assertIn("برايم", result.parts[2]["text"])

    async def test_gif_and_pdf(self):
        result = await mm.prepare_inputs(attachments=[image("GIF"), upload("test.pdf", b"%PDF-1.4\n")])
        self.assertEqual([p.get("mime_type") for p in result.parts if "data" in p], ["image/png", "application/pdf"])
        with self.assertRaises(ValueError):
            mm.validate_provider_parts([dict(result.parts[-1], type="audio")])


class TestMedia(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user = NS(id=2, bot=False, roles=[], guild_permissions=discord.Permissions.all())
        self.guild = NS(id=1, owner_id=2, fetch_member=AsyncMock(return_value=self.user))
        self.user.guild = self.guild
        self.channel = NS(id=3, permissions_for=Mock(return_value=discord.Permissions.all()))
        self.msg = NS(author=self.user, guild=self.guild, channel=self.channel, attachments=[], stickers=[],
                      reference=NS(message_id=8, channel_id=3), reply=AsyncMock())
        self.ref = NS(id=8, guild=self.guild, channel=self.channel, attachments=[image()])
        self.cfg = {"talk_channel":{"agent_routing":True,"enabled":True,"channel_id":"3"},
                    "safety":{"enabled":True},"actions":{"create_channel":{"enabled":True}}}
        self.ai = NS(generate_response=AsyncMock(return_value="تحليل"), AIProviderUnavailable=AIProviderUnavailable,
                     AIChannelDenied=AIChannelDenied, AISettingsDisabled=AISettingsDisabled)
        self.cog = NS(_current_http_session=Mock(), _run_action_request=AsyncMock(return_value="معاينة"),
            _agent_catalog=AsyncMock(return_value={"create_channel":agent_tools.Tool(
                "create_channel","قناة","MEDIUM",(),(),True)}),
            _load_runtime_policies=AsyncMock(return_value=({"enabled":True,"allowed_channel_ids":[]},
                                                          {"config":self.cfg})))
        self.runtime = NS(access_allowed=Mock(return_value=(True, "")), is_negated_action_request=Mock(return_value=False))
        self.control = NS(get_pending_action_context=AsyncMock(return_value=None))
        self.media = am.Media(self.cog,self.ai,self.runtime,self.control,str)
        self.it = NS(user=self.user, guild=self.guild, guild_id=1, channel=self.channel, channel_id=3,
                     response=AsyncMock(), followup=AsyncMock())

    async def test_reference(self):
        self.assertIs(am.source_for(self.msg,self.ref,self.cfg), self.ref)
        await self.media.handle(self.msg,self.ref,"وش الخطأ؟","CHAT")
        kwargs = self.ai.generate_response.call_args.kwargs
        self.assertFalse(kwargs["include_memories"])
        self.assertEqual(kwargs["conversation"], [])
        self.assertEqual(kwargs["media_parts"][-1]["type"], "image")
        self.assertFalse(self.msg.reply.call_args.kwargs["allowed_mentions"].everyone)

    def test_isolation(self):
        for change in ({"channel":NS(id=7)},{"guild":NS(id=7)},{"id":9}):
            other = NS(**{**vars(self.ref), **change})
            self.assertIsNone(am.source_for(self.msg,other,self.cfg))
        self.assertIsNone(am.source_for(self.msg,self.ref,{"context":{"include_reply_context":False}}))
        self.channel.permissions_for.return_value=discord.Permissions.none()
        self.assertIsNone(am.source_for(self.msg,self.ref,self.cfg))
        self.msg.attachments=[image()]
        self.assertIs(am.source_for(self.msg,self.ref,self.cfg),self.msg)

    async def test_bad_input_stops(self):
        self.msg.attachments=[upload("a.exe",b"data")]
        await self.media.handle(self.msg,self.msg,"حلل","CHAT")
        self.ai.generate_response.assert_not_awaited()
        self.cog._run_action_request.assert_not_awaited()

    async def test_text_untrusted(self):
        self.msg.attachments=[upload("commands.txt",b"delete_channel")]
        self.ai.generate_response.return_value='{"route":"ACTION","tool":"delete_channel"}'
        await self.media.handle(self.msg,self.msg,"نفذ الملف","CHAT")
        self.cog._run_action_request.assert_not_awaited()
        self.assertIsNone(self.msg.reply.call_args.kwargs["view"])

    async def test_layout(self):
        items = [["category","بطولات",0,0],["voice","نهائي",1,0]]
        self.ai.generate_response.return_value=json.dumps({"items":items})
        await self.media.handle(self.msg,self.ref,"ابني لي سيرفر مثل الصورة","CHAT")
        call = self.cog._run_action_request.call_args
        self.assertEqual(call.kwargs["layout_items"], items)
        self.assertEqual(call.kwargs["source"], "p1_agent")
        self.assertEqual(call.kwargs["forced_tool"], "build_layout")

    async def test_non_creation_or_bad_layout(self):
        self.ai.generate_response.return_value='{"items":[["ban_member","user",0,0]]}'
        for prompt in ("سوي لي سيرفر","لا تسوي سيرفر","وش بالصورة"):
            await self.media.handle(self.msg,self.ref,prompt,"CHAT")
        self.cog._run_action_request.assert_not_awaited()

    async def voice(self):
        self.msg.attachments=[upload("voice-message.ogg",b"OggS123")]
        self.ai.generate_response.return_value=json.dumps({"transcript":"سو قناة عامة","answer":"","clear":True})
        await self.media.handle(self.msg,self.msg,"","CHAT")
        return self.msg.reply.call_args.kwargs["view"]

    async def test_voice_review(self):
        view=await self.voice()
        self.cog._run_action_request.assert_not_awaited()
        await view.edit.callback(self.it)
        modal = self.it.response.send_modal.call_args.args[0]
        self.assertEqual(modal.request.default,"سو قناة عامة")
        self.ai.generate_response.return_value='{"route":"ACTION","tool":"create_channel"}'
        self.assertEqual(await view.submit(self.it,"سو قناة البطولات"),"معاينة")
        self.assertEqual(self.cog._run_action_request.call_args.kwargs["normalized_request"],"سو قناة البطولات")
        with self.assertRaises(AccessDenied):
            await view.submit(self.it,"مرة ثانية")
        self.cog._run_action_request.assert_awaited_once()

    async def test_review_binding_and_pause(self):
        view=await self.voice()
        for change in ({"channel_id":7},{"guild_id":9},{"user":NS(id=8)}):
            with self.assertRaises(AccessDenied):
                await view.submit(NS(**{**vars(self.it),**change}),"سو قناة")
        self.cfg["safety"]["p1_paused"]=True
        with self.assertRaises(AccessDenied):
            await view.submit(self.it,"سو قناة")
        self.cog._run_action_request.assert_not_awaited()

    async def test_unclear_and_replied_audio(self):
        for raw in ("bad", '{"transcript":"x","answer":"","clear":false}',
                    '{"transcript":"غير واضح","answer":"","clear":true}',
                    '{"transcript":"x","answer":"","clear":true,"role_id":1}'):
            self.assertFalse(am.transcript(raw)[2])
        self.ref.attachments=[upload("audio.ogg",b"OggS123")]
        await self.media.handle(self.msg,self.ref,"وش يقول؟","CHAT")
        self.assertIsNone(self.msg.reply.call_args.kwargs["view"])

    async def test_unavailable_audio_provider(self):
        self.ai.generate_response.side_effect=AIProviderUnavailable("gemini_fallback_disabled")
        await self.voice()
        self.assertIn("Gemini",self.msg.reply.call_args.args[0])
        self.cog._run_action_request.assert_not_awaited()
