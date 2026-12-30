from types import SimpleNamespace as Obj

from prime_ai import admin_intent as intake, bulk_rename, category_preview, agent_actions

GID = 111111111111111111
CID = 222222222222222222
CAT = 333333333333333333
UID = 444444444444444444
RID = 555555555555555555
BOT = 666666666666666666
MID = 777777777777777777


def fixture():
    channel = Obj(id=CID, name="◇ 𝕎𝕖𝕝𝕔𝕠𝕞𝕖", type=Obj(value=0))
    category = Obj(id=CAT, name="📁 𝘌𝘕𝘛𝘙𝘠", type=Obj(value=4))
    member = Obj(id=UID, name="leon", global_name="𝓛𝓮𝓸𝓷", display_name="لـيـون", bot=False)
    role = Obj(id=RID, name="💎 𝕍𝕀ℙ")
    guild = Obj(id=GID, channels=[channel, category], members=[member], roles=[role], chunked=True)
    return Obj(guild=guild, channel=channel, author=member, reference=None), member


def action(text, message, reference=None, pending=False):
    result = intake.resolve(text, message, reference, BOT, pending=pending)
    assert result is not None and not result.question
    return result.steps[0]


def test_named_channel_rename_keeps_payload_and_resolves_unicode():
    msg, _ = fixture()
    actual = action("لو سمحت غير اسم قناة Welcome إلى ◇ 𝑬𝑵𝑻𝑹𝒀", msg)
    assert actual == {"tool": "rename_channel", "arguments": {"channel_id": str(CID), "name": "◇ 𝑬𝑵𝑻𝑹𝒀"}}


def test_plain_arabic_name_and_role_grant():
    msg, _ = fixture()
    result = action("عطي ليون رتبة VIP", msg)
    assert result["arguments"] == {"user_id": str(UID), "role_id": str(RID)}
    assert result["tool"] == "assign_role"


def test_channel_lock_open_and_role_name_color():
    msg, _ = fixture()
    assert action("سكر قناة Welcome", msg)["arguments"] == {"channel_id": str(CID), "mode": "read_only"}
    assert action("افتح هنا", msg)["arguments"]["mode"] == "open"
    assert action("غير اسم رتبة VIP إلى 𝑬𝑳𝑰𝑻𝑬", msg)["arguments"] == {"role_id": str(RID), "name": "𝑬𝑳𝑰𝑻𝑬"}
    assert action("غير لون رتبة VIP إلى #FFA600", msg)["arguments"]["color"] == "#FFA600"


def test_timeout_and_reason_are_resolved_locally():
    msg, _ = fixture()
    result = action("عطي ليون تايم اوت عشر دقايق بسبب الإزعاج", msg)
    assert result["tool"] == "timeout_member"
    assert result["arguments"] == {"user_id": str(UID), "minutes": 10, "reason": "الإزعاج"}
    assert action("تايم اوت leon لمدة ساعتين", msg)["arguments"]["minutes"] == 120


def test_reply_to_human_is_verified_for_target_not_inferred_from_bot():
    msg, member = fixture()
    msg.reference = Obj(message_id=MID)
    ref = Obj(id=MID, guild=msg.guild, channel=msg.channel, author=member)
    assert action("اطرد هذا الشخص", msg, ref)["arguments"]["user_id"] == str(UID)
    ref.channel = Obj(id=999999999999999999)
    assert intake.resolve("اطرد هذا الشخص", msg, ref, BOT).question
    ref.channel = msg.channel
    ref.author = Obj(id=BOT, bot=True)
    assert intake.resolve("اطرد هذا الشخص", msg, ref, BOT).question


def test_ambiguity_has_a_bound_one_field_continuation():
    msg, _ = fixture()
    msg.guild.roles.append(Obj(id=999999999999999999, name="VIP"))
    text = "عط ليون رتبة VIP"
    result = intake.resolve(text, msg)
    assert result.question and not result.steps and result.missing == ("role", "VIP")
    pending = intake.pending_context(text, result)
    assert intake.continue_pending(pending, "نعم")[0] is None
    assert intake.continue_pending(pending, "إلغاء")[0] == ""
    canonical, error = intake.continue_pending(pending, f"<@&{RID}>")
    assert not error and str(RID) in canonical
    assert action(canonical, msg, pending=True)["arguments"]["role_id"] == str(RID)


def test_missing_duration_saved_and_validated():
    msg, _ = fixture()
    prompt = "عطي ليون تايم اوت"
    result = intake.resolve(prompt, msg)
    assert result.missing == ("duration", "")
    state = intake.pending_context(prompt, result)
    assert intake.continue_pending(state, "نعم")[0] is None
    revised, _ = intake.continue_pending(state, "نص ساعة")
    assert action(revised, msg, pending=True)["arguments"]["minutes"] == 30


def test_compound_local_plan_all_or_none():
    msg, _ = fixture()
    result = intake.resolve("سكر قناة Welcome ثم غير وصف قناة Welcome إلى «أهلًا ثم مرحبًا»", msg)
    assert [step["tool"] for step in result.steps] == ["set_channel_mode", "set_channel_topic"]
    assert result.steps[1]["arguments"]["topic"] == "أهلًا ثم مرحبًا"
    denied = intake.resolve("سكر قناة Welcome ثم اطرد ليون", msg)
    assert denied.question and not denied.steps
    ambiguous = intake.resolve("سكر قناة Welcome ثم اقفل قناة مفقودة", msg)
    assert ambiguous.question and not ambiguous.steps
    result = intake.resolve("سكر قناة Welcome وغير وصف قناة Welcome إلى «النص»", msg)
    assert len(result.steps) == 2


def test_never_convert_questions_negation_schedules_or_private_voice_drafts():
    msg, _ = fixture()
    for text in ("هل تقدر تطرد ليون؟", "لا تطرد ليون", "اطرد ليون بكرة", "كيف اقفل قناة Welcome", "اقفل قناة Welcome بعد ساعة", "اقفل قناة Welcome كل يوم",
                 "سوي قناة صوتية خاصه برتبة VIP", "افتح تذكرة"):
        assert intake.resolve(text, msg) is None, text
    msg.edited_at = 1
    assert intake.resolve("سكر قناة Welcome", msg) is None


def test_named_text_room_creation_and_unban_and_message():
    msg, _ = fixture()
    result = action("جهز قناة نصية باسم نقاش عام تحت قسم ENTRY", msg)
    assert result["tool"] == "create_channel" and result["arguments"]["category_id"] == str(CAT)
    assert action("فك الحظر عن <@444444444444444444>", msg)["tool"] == "unban_member"
    result = action("ارسل في قناة Welcome «مرحبًا بالجميع»", msg)
    assert result["arguments"] == {"channel_id": str(CID), "content": "مرحبًا بالجميع"}


def test_literal_role_edit_actions_and_status():
    assert agent_actions.explicit_action(f"غير لون رتبة <@&{RID}> إلى #ffffff", CID)["tool"] == "edit_role"
    assert agent_actions.explicit_action(f"احذف رتبة <@&{RID}>", CID)["tool"] == "delete_role"
    assert intake.status_request("وش صار على آخر أمر؟")
    report = intake.status({"operation_id": "op", "status": "FAILED",
                            "steps": [{"status": "SUCCESS"}, {"status": "FAILED", "error": "AccessDenied", "error_detail": "protected_channel"}]})
    assert "protected_channel" in report and "نجح: 1" in report
    assert "ما لقيت" in intake.status(None)


def test_extra_unicode_styles_and_plain_restore():
    assert category_preview.plain_text("🅿🆁🅸🅼🅴") == "PRIME"
    assert category_preview.plain_text("🅐🅑🅒") == "ABC"
    assert category_preview.styled("𝕎𝕖𝕝𝕔𝕠𝕞𝕖", ("PLAIN", "")) == "Welcome"
    assert bulk_rename.parse("رجع كل الأقسام للخط العادي") == ("categories", ("PLAIN", ""))

def test_current_channel_multiline_name_and_reply_target_frozen_before_duration():
    msg, member = fixture()
    actual = action("غير اسم القناة إلى نقاش الأعضاء", msg)
    assert actual["arguments"] == {"channel_id": str(CID), "name": "نقاش الأعضاء"}
    msg.reference = Obj(message_id=MID)
    ref = Obj(id=MID, guild=msg.guild, channel=msg.channel, author=member)
    prompt = "عط هذا الشخص تايم اوت"
    result = intake.resolve(prompt, msg, ref, BOT)
    assert result.missing == ("duration", "")
    state = intake.pending_context(prompt, result)
    revised, _ = intake.continue_pending(state, "عشر دقايق")
    msg.reference = None
    assert action(revised, msg, pending=True)["arguments"] == {"user_id": str(UID), "minutes": 10}
