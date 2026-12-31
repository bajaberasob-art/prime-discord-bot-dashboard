import unittest
from collections import OrderedDict
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from cogs.moderation import clean_messages, Moderation
from cogs.community import Community


class CleanTests(unittest.IsolatedAsyncioTestCase):
    async def test_amount_paginates_without_deleting_new_messages(self):
        channel = NS(purge=AsyncMock(side_effect=[
            [NS(id=i) for i in range(900, 1000)],
            [NS(id=i) for i in range(850, 900)],
        ]))
        self.assertEqual(await clean_messages(channel, 1000, 150), 150)
        args = [call.kwargs for call in channel.purge.await_args_list]
        self.assertEqual([a["limit"] for a in args], [100, 50])
        self.assertEqual([a["before"].id for a in args], [1000, 900])

    async def test_all_has_no_total_cap_and_empty_channel_is_safe(self):
        channel = NS(purge=AsyncMock(side_effect=[
            [NS(id=i) for i in range(900, 1000)],
            [NS(id=i) for i in range(800, 900)],
            [NS(id=799)],
        ]))
        self.assertEqual(await clean_messages(channel, 1000), 201)
        channel.purge = AsyncMock(return_value=[])
        self.assertEqual(await clean_messages(channel, 1000), 0)

    def test_slash_group_has_two_modes(self):
        self.assertEqual({command.name for command in Moderation.clean.commands}, {"amount", "all"})

    async def test_normal_chat_does_not_query_ticket_table_on_every_message(self):
        cog = NS(_non_ticket_channels=OrderedDict())
        message = NS(author=NS(bot=False), guild=NS(id=1), channel=NS(id=3))
        with patch("cogs.community.get_ticket_by_channel", new=AsyncMock(return_value=None)) as query:
            for _ in range(10):
                await Community.on_message(cog, message)
            query.assert_awaited_once_with(3)
            cog._non_ticket_channels[3] = 0
            await Community.on_message(cog, message)
            self.assertEqual(query.await_count, 2)
