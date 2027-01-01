"""Recovery regression tests: bounded SQLite and pure diagnosis/recall."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database
import guild_backup
import guild_backup_compat as compat
import guild_backup_assets as assets
import system_diagnostics
from prime_ai.long_memory import terms, select_turns, select_excerpts


class CompatibleRestoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "test.db"
        self.db_url = patch.object(database, "DB_NAME", str(self.path))
        self.db_url.start()
        self.addCleanup(self.db_url.stop)
        self.addCleanup(self.temp.cleanup)
        with sqlite3.connect(self.path) as db:
            db.executescript("""
                CREATE TABLE guild_settings(guild_id INTEGER PRIMARY KEY, prefix TEXT NOT NULL,
                    new_setting TEXT NOT NULL DEFAULT 'new');
                CREATE TABLE users(user_id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL, balance INTEGER);
                CREATE TABLE welcome_background_assets(guild_id INTEGER NOT NULL, slot INTEGER NOT NULL DEFAULT 1,
                    image_data BLOB, PRIMARY KEY(guild_id,slot));
                CREATE TABLE profile_store_sessions(guild_id INTEGER, session_hash TEXT PRIMARY KEY);
                INSERT INTO guild_settings VALUES(1,'!','keep'),(2,'?','other');
                INSERT INTO users VALUES(10,1,55),(20,2,100);
                INSERT INTO welcome_background_assets VALUES(1,2,X'42');
                INSERT INTO profile_store_sessions VALUES(1,'session');
            """)

    def file(self, tables, **extra):
        return json.dumps(dict(format=guild_backup.BACKUP_FORMAT, version=1, guild_id="1",
                               created_at="2026-12-30", tables=tables, **extra)).encode()

    def reading(self, sql):
        with sqlite3.connect(self.path) as db:
            return db.execute(sql).fetchall()

    def test_old_export_selective_no_delete_or_reset_new_columns(self):
        raw = self.file({
            "guild_settings": {"columns": ["prefix", "guild_id", "retired"], "rows": [["$",1,"old"]]},
            "users": {"columns": ["user_id","guild_id","balance"], "rows": [[10,1,999]]},
            "retired_table": {"columns": ["guild_id"], "rows": [[1]]},
        })
        report = compat.preview(1, raw)
        self.assertEqual(report["ready_count"], 2)
        self.assertFalse(report["strict_compatible"])
        result = compat.restore(1, raw, ["guild_settings"], expected_digest=report["digest"])
        self.assertEqual(result["row_count"], 1)
        self.assertEqual(self.reading("SELECT * FROM guild_settings ORDER BY guild_id"), [(1,"$","keep"),(2,"?","other")])
        self.assertEqual(self.reading("SELECT balance FROM users WHERE user_id=10"), [(55,)])

    def test_legacy_image_slot_preserves_second_slot(self):
        raw = self.file({"welcome_background_assets": {
            "columns": ["guild_id","image_data"],
            "rows": [[1, {"$prime_backup_binary":"QQ=="}]]}})
        report=compat.preview(1,raw)
        self.assertEqual(report["ready_count"],1)
        compat.restore(1, raw, ["welcome_background_assets"], expected_digest=report["digest"])
        self.assertEqual(self.reading("SELECT slot,image_data FROM welcome_background_assets ORDER BY slot"),[(1,b"A"),(2,b"B")])

    def test_foreign_primary_key_conflict_rolls_back_every_table(self):
        raw=self.file({
            "guild_settings":{"columns":["guild_id","prefix"],"rows":[[1,"$"]]},
            "users":{"columns":["user_id","guild_id","balance"],"rows":[[20,1,999]]}})
        report=compat.preview(1,raw)
        with self.assertRaises(guild_backup.GuildBackupError):
            compat.restore(1,raw,["guild_settings","users"],expected_digest=report["digest"])
        self.assertEqual(self.reading("SELECT prefix FROM guild_settings WHERE guild_id=1"),[("!",)])
        self.assertEqual(self.reading("SELECT guild_id,balance FROM users WHERE user_id=20"),[(2,100)])

    def test_wrong_guild_digest_and_session_recovery_are_refused(self):
        raw=self.file({"profile_store_sessions":{"columns":["guild_id","session_hash"],"rows":[[1,"old"]]}})
        report=compat.preview(1,raw)
        self.assertEqual(report["ready_count"],0)
        with self.assertRaises(guild_backup.GuildBackupError):
            compat.preview(2,raw)
        with self.assertRaises(guild_backup.GuildBackupError):
            compat.restore(1,raw,["profile_store_sessions"],expected_digest=report["digest"])
        with self.assertRaises(guild_backup.GuildBackupError):
            compat.restore(1,raw,["profile_store_sessions"],expected_digest="bad")
        self.assertEqual(self.reading("SELECT session_hash FROM profile_store_sessions"),[("session",)])
        body,_=guild_backup.create_guild_backup(1)
        self.assertNotIn("profile_store_sessions",json.loads(body)["tables"])

    def test_portable_custom_image_survives_missing_original_file(self):
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE user_profile_custom_avatars(guild_id INTEGER, user_id INTEGER, asset_path TEXT, width INTEGER, height INTEGER, PRIMARY KEY(guild_id,user_id))")
            db.execute("INSERT INTO user_profile_custom_avatars VALUES(1,10,'custom-avatars/1/10/photo.png',16,16)")
        old=Path(self.temp.name)/"custom-avatars/1/10/photo.png"
        old.parent.mkdir(parents=True)
        from PIL import Image
        Image.new("RGB",(16,16),"gold").save(old)
        original=old.read_bytes()
        with patch.object(assets,"_root",return_value=Path(self.temp.name)):
            raw, summary=guild_backup.create_guild_backup(1)
            self.assertEqual(summary["asset_count"],1)
            old.unlink()
            report=compat.preview(1,raw)
            self.assertGreater(report["ready_count"],0)
            # Sanitizer behavior is covered separately by the profile-store tests.
            with patch.object(assets,"_normalize",return_value={"data":original,"width":16,"height":16,"extension":".png"}):
                compat.restore(1,raw,["user_profile_custom_avatars"],expected_digest=report["digest"])
            restored=self.reading("SELECT asset_path FROM user_profile_custom_avatars")[0][0]
            self.assertNotEqual(restored,"custom-avatars/1/10/photo.png")
            self.assertEqual((Path(self.temp.name)/restored).read_bytes(),original)

    def test_asset_path_is_scoped_and_digest_checked(self):
        record={"guild_id":1,"user_id":10,"asset_path":"custom-avatars/1/10/photo.png"}
        with patch.object(assets,"_root",return_value=Path(self.temp.name)):
            self.assertEqual(assets.profile_path("user_profile_custom_avatars",record).name,"photo.png")
            with self.assertRaises(ValueError):
                assets.profile_path("user_profile_custom_avatars",dict(record,asset_path="custom-avatars/2/10/photo.png"))
            with self.assertRaises(ValueError):
                assets.source_for("user_profile_custom_avatars",record,{record["asset_path"]:{"data":"QQ==","sha256":"bad"}})


class DiagnosticsAndRecall(unittest.TestCase):
    def test_diagnostic_statuses_and_safe_actions(self):
        result=system_diagnostics.report(connected=False,latency_ms=None,database_ok=True,
          provider_routes={"g":{"health":"cooldown"}},permissions={"إرسال":False},
          resource_values={"event_loop_p95_ms":300,"disk_free_mb":10},ai_enabled=True)
        self.assertEqual(result["summary"],{"ok":1,"warning":4,"error":1,"unknown":0})
        self.assertIn("ai",{row["action"] for row in result["checks"]})

    def test_older_relevant_memory_with_recent_turns_preserved(self):
        rows=[{"user_content":"حديث جديد "+str(i),"assistant_content":str(i)} for i in range(30)]
        rows[27]={"user_content":"مشروع البرمجة في عدن","assistant_content":"تفاصيل المشروع"}
        picked=select_turns(rows,4,"تذكر البرمجه",recent_turns=2)
        self.assertEqual(picked[:2],rows[:2])
        self.assertIn(rows[27],picked)
        self.assertEqual(len(picked),4)
        self.assertEqual(select_turns(rows,2,"كمل"),rows[:2])
        self.assertIn("برمجه",terms("البرمجة"))
        older=[{"role":"user","content":"المشروع البرمجي"}]+[{"role":"assistant","content":str(i)} for i in range(10)]
        self.assertIn(older[0],select_excerpts(older,"مشروع برمجي",limit=2))


if __name__ == "__main__":
    unittest.main()
