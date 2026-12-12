import asyncio
import os
import tempfile
import unittest

import database
from prime_games.engine import ensure_game_schema, list_active_sessions
from prime_games.lobbies import (
    ensure_lobby_schema, create_lobby, bind_lobby_message, change_membership,
    start_lobby, list_lobbies, close_lobby_as_manager, quick_join, invite_code, get_lobby,
)


class ArcadeLobbyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old = database.DB_NAME
        self.tmp = tempfile.TemporaryDirectory()
        database.DB_NAME = os.path.join(self.tmp.name,"arcade.sqlite")
        await database.init_db()
        await ensure_game_schema()
        await ensure_lobby_schema()

    async def asyncTearDown(self):
        database.DB_NAME = self.old
        self.tmp.cleanup()

    async def room(self):
        lobby = await create_lobby(10,20,30,"xo",2)
        self.assertTrue(await bind_lobby_message(lobby["id"],10,99))
        return lobby["id"]

    async def test_concurrent_join_cannot_overfill(self):
        room = await self.room()
        results = await asyncio.gather(
            change_membership(room,10,31,"join",message_id=99),
            change_membership(room,10,32,"join",message_id=99),
            return_exceptions=True)
        self.assertEqual(sum(isinstance(x,dict) for x in results),1)
        self.assertEqual(len((await list_lobbies(10))[0]["players"]),2)

    async def test_start_is_atomic_and_idempotent(self):
        room = await self.room()
        with self.assertRaisesRegex(ValueError,"not_enough_players"):
            await start_lobby(room,10,30,99)
        await change_membership(room,10,31,"join",message_id=99)
        with self.assertRaisesRegex(ValueError,"host_only"):
            await start_lobby(room,10,31,99)
        a,b = await asyncio.gather(start_lobby(room,10,30,99),start_lobby(room,10,30,99))
        self.assertEqual(a["id"],b["id"])
        self.assertEqual(a["players"],[30,31])
        self.assertEqual(a["message_id"],99)
        self.assertEqual(len(await list_active_sessions(10)),1)
        self.assertFalse(await close_lobby_as_manager(room,10))

    async def test_guild_and_message_isolation(self):
        room = await self.room()
        for guild,message in ((11,99),(10,100)):
            with self.assertRaisesRegex(ValueError,"lobby_unavailable"):
                await change_membership(room,guild,31,"join",message_id=message)
        self.assertEqual(await list_lobbies(11),[])
        self.assertFalse(await close_lobby_as_manager(room,11))
        self.assertTrue(await close_lobby_as_manager(room,10))
        self.assertEqual(await list_lobbies(10),[])

    async def test_leave_duplicate_and_registry_validation(self):
        room = await self.room()
        for _ in range(2):
            await change_membership(room,10,31,"join")
        result = await change_membership(room,10,31,"leave")
        self.assertEqual(result["players"],[30])
        with self.assertRaisesRegex(ValueError,"host_must_cancel"):
            await change_membership(room,10,30,"leave")
        with self.assertRaises(ValueError):
            await create_lobby(10,20,30,"not_a_game",2)
        with self.assertRaises(ValueError):
            await create_lobby(10,20,30,"xo",10)


    async def test_quick_join_is_channel_scoped_and_capacity_safe(self):
        room=await self.room()
        self.assertIsNone(await quick_join(10,21,31,"xo"))
        self.assertIsNone(await quick_join(11,20,31,"xo"))
        a,b=await asyncio.gather(quick_join(10,20,31,"xo"),quick_join(10,20,32,"xo"))
        self.assertEqual(sum(x is not None for x in (a,b)),1)
        winner=31 if a is not None else 32
        self.assertEqual((await quick_join(10,20,winner,"xo"))["id"],room)
        self.assertEqual(len((await list_lobbies(10))[0]["players"]),2)


    async def test_invite_rooms_reject_public_join_and_hide_secret(self):
        code=invite_code()
        lobby=await create_lobby(10,20,30,"xo",2,code=code)
        self.assertTrue(lobby["locked"])
        self.assertNotIn("invite_digest",lobby)
        self.assertNotIn(code,str(lobby))
        await bind_lobby_message(lobby["id"],10,99)
        self.assertIsNone(await quick_join(10,20,31,"xo"))
        with self.assertRaisesRegex(ValueError,"invite_required"):
            await change_membership(lobby["id"],10,31,"join",message_id=99)
        with self.assertRaisesRegex(ValueError,"invite_required"):
            await change_membership(lobby["id"],10,31,"join",message_id=99,code="wrong")
        joined=await change_membership(lobby["id"],10,31,"join",message_id=99,code=code)
        self.assertEqual(joined["players"],[30,31])
        self.assertNotIn("invite_digest",await get_lobby(lobby["id"]))
