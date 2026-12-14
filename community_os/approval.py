"""Two independent invocations. Every invocation still runs its own command checks."""

import hashlib
import json
import time
from .store import transaction
from .automation import DEFAULT


async def approve_bulk(interaction, command, *parameters):
    gid = interaction.guild.id
    async with transaction(gid, True) as s:
        tables = await s.rows(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='prime_community_state'"
        )
        if not tables:
            return True
        cfg = await s.get("config", 0, DEFAULT)
        if not (cfg["enabled"] and cfg["dual"]):
            return True
        actor = interaction.user
        if not actor.guild_permissions.administrator:
            return False
        raw = json.dumps(
            [cfg["revision"], interaction.channel.id, command, parameters],
            sort_keys=True,
        )
        key = hashlib.sha256(raw.encode()).hexdigest()
        pending = await s.get("bulk", key)
        now = int(time.time())
        if pending and pending["until"] > now:
            if pending["by"] == str(actor.id):
                return False
            other = interaction.guild.get_member(int(pending["by"]))
            if not other or not other.guild_permissions.administrator:
                return False
            await s.drop("bulk", key)
            await s.put(
                "approved", time.time_ns(), [command, pending["by"], str(actor.id), key]
            )
            return True
        await s.put("bulk", key, dict(by=str(actor.id), until=now + 300))
        return False


WAIT = "الموافقة الثنائية مفعلة. يلزم أن يرسل مسؤولان مختلفان الأمر نفسه بالمعطيات ذاتها في القناة نفسها خلال خمس دقائق."
