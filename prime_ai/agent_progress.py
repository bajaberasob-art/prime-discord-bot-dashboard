"""One editable staff-channel receipt per turn. No prompts or tool arguments."""
import asyncio
import time
from contextlib import asynccontextmanager

import discord

from .agent_plans import progress


def card(title, body, started, color=0x9284FA, *, initial=False):
    elapsed = max(0, time.monotonic() - started)
    seconds = f"{elapsed:.1f}" if elapsed < 10 else str(int(elapsed))
    heading = f"{title}  ·  {seconds} ث" if not initial else title
    embed = discord.Embed(title=heading, description=body, color=color)
    return embed.set_footer(text="AIGES  •  A1 Agent")


def outcome(steps, registry, started):
    complete = bool(steps) and all(step.get("status") == "SUCCESS" for step in steps)
    title = "✅ تم التنفيذ" if complete else "⚠️ لم يكتمل التنفيذ"
    if steps and steps[0].get("rename_state", {}).get("full_review"):
        count = sum(step.get("status") == "SUCCESS" for step in steps)
        failed = sum(step.get("status") == "FAILED" for step in steps)
        details = f"تم تعديل {count} من {len(steps)} اسمًا. تعثّر: {failed} · لم يُنفّذ: {len(steps)-count-failed}."
    else:
        details = progress(steps, registry) if steps else "تعذّر التحقق من النتائج."
    return card(title, "**نتائج الخطوات**\n" + details, started, 0x39C99B if complete else 0xEEAD54)


class StaffProgress:
    def __init__(self, request, *, existing=None, steps=None):
        self.steps = steps
        self.request = request
        self.message = existing
        self.task = None
        self.phase = "أراجع طلبك…"
        self.finished = False

    async def __aenter__(self):
        self.started = time.monotonic()
        if self.message is not None:
            self.phase = "أتحقق من الصلاحيات وأتابع الخطوات المعتمدة."
            try:
                await self.message.edit(content=None, view=None, embed=card("⏳ جاري التنفيذ", self.phase, self.started, initial=True))
            except discord.HTTPException:
                pass
            else:
                self.task = asyncio.create_task(self._tick())
        elif self.request is not None:
            try:
                self.message = await self.request.reply(
                    embed=card("💭 أفكّر", self.phase, self.started, initial=True),
                    mention_author=False, allowed_mentions=discord.AllowedMentions.none(),
                )
            except discord.HTTPException:
                # No embed permission. Keep the normal response path available.
                self.request = None
            else:
                self.task = asyncio.create_task(self._tick())
        return self

    async def _tick(self):
        try:
            while True:
                await asyncio.sleep(5)
                phase = self.phase
                if self.steps:
                    count = sum(step.get("status") == "SUCCESS" for step in self.steps)
                    phase = f"اكتمل {count} من {len(self.steps)} خطوات."
                await self.message.edit(embed=card("⏳ جاري العمل", phase, self.started))
        except discord.HTTPException:
            return

    async def _stop(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None

    async def finish(self, title, text, *, color=0x9284FA, view=None):
        await self._stop()
        payload = dict(embed=card(title, text, self.started, color), view=view,
                       allowed_mentions=discord.AllowedMentions.none())
        try:
            await self.message.edit(**payload)
        except discord.NotFound:
            if self.request is None:
                raise
            self.message = await self.request.reply(mention_author=False, **payload)
        self.finished = True
        return self.message

    async def __aexit__(self, exc_type, *_):
        await self._stop()
        if self.message is None or self.finished:
            return
        try:
            if exc_type:
                await self.finish("⚠️ تعذّر إكمال الطلب", "راجع الحالة قبل إعادة المحاولة.", color=0xEEAD54)
            else:
                # A separate interactive flow took over, or policy required silence.
                await self.message.delete()
        except discord.HTTPException:
            pass


@asynccontextmanager
async def executing(original, steps, registry):
    """Only announce confirmed step statuses. A Discord edit must never retry a write."""
    async with StaffProgress(None, existing=original, steps=steps) as receipt:
        try:
            yield
        finally:
            if original is not None:
                await receipt._stop()
                receipt.finished = True
                try:
                    await original.edit(content=None, view=None, embed=outcome(steps, registry, receipt.started))
                except discord.HTTPException:
                    pass
