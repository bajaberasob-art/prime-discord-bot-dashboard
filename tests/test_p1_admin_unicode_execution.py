from types import SimpleNamespace
from prime_ai import bulk_rename, category_preview, agent_actions
from channel_actions import literal_channel_name


def test_unicode_styles_recover_source_and_preserve_language():
    style = category_preview.sample_style("𝑬𝑵𝑻𝑹𝒀")
    assert category_preview.plain_text("ℬ𝕠𝕥 ᴘʀɪᴍᴇ") == "Bot prime"
    assert category_preview.styled("ℬ𝕠𝕥 | مرحبا | 世界", style) == "𝑩𝒐𝒕 | مرحبا | 世界"
    assert category_preview.plain_text("ＡⒷℂ") == "ABC"
    assert category_preview.styled("Bot", category_preview.sample_style("ℬℰℒ")) == "ℬℴ𝓉"


def test_bulk_accepts_natural_arabic_and_keeps_scope():
    style = category_preview.sample_style("𝑬𝑵𝑻𝑹𝒀")
    assert bulk_rename.parse("غيّر خط كل الأقسام لهذا الخط 𝑬𝑵𝑻𝑹𝒀") == ("categories", style)
    assert bulk_rename.parse("بدل خط جميع القنوات لهذا الخط 𝑬𝑵𝑻𝑹𝒀") == ("channels", style)
    assert bulk_rename.parse("هل تغير كل الأقسام لهذا الخط 𝑬𝑵𝑻𝑹𝒀؟") is None


def test_full_review_contains_exact_targets_and_rejects_tampering():
    style = category_preview.sample_style("𝑬𝑵𝑻𝑹𝒀")
    steps = [bulk_rename.make_step(str(100000000000000000+i), "ℬ𝕠𝕥", style) for i in range(12)]
    plan = bulk_rename.full_plan(steps, 2, reasons=["protected"])
    assert bulk_rename.valid_full(plan)
    assert "protected" in bulk_rename.report(plan)
    assert not bulk_rename.valid_full(plan + [plan[0]])
    plan[-1]["arguments"]["name"] = "forged"
    assert not bulk_rename.valid_full(plan)


def test_direct_name_preserves_unicode_and_symbols():
    step = agent_actions.explicit_action("غير اسم القناة إلى «◇ 𝑬𝑵𝑻𝑹𝒀»", 42)
    assert step["arguments"]["name"] == "◇ 𝑬𝑵𝑻𝑹𝒀"
    assert literal_channel_name(step["arguments"]["name"]) == "◇ 𝑬𝑵𝑻𝑹𝒀"
    assert literal_channel_name(step["arguments"]["name"], text_channel=True) == "◇-𝑬𝑵𝑻𝑹𝒀"


def test_named_resolution_uses_normalized_name_but_rejects_duplicates():
    item = SimpleNamespace(id=123456789012345678, name="◇ 𝕎𝕖𝕝𝕔𝕠𝕞𝕖", type=SimpleNamespace(value=4))
    guild = SimpleNamespace(channels=[item])
    result = agent_actions.named_rename("غير اسم قسم Welcome إلى 𝑬𝑵𝑻𝑹𝒀", guild)
    assert result == ("غير اسم <#123456789012345678> إلى «𝑬𝑵𝑻𝑹𝒀»", 1)
    guild.channels.append(SimpleNamespace(id=222222222222222222, name="Welcome", type=item.type))
    assert agent_actions.named_rename("غير اسم قسم Welcome إلى new", guild) == ("", 2)


def test_status_does_not_guess():
    assert bulk_rename.diagnostic_request("ليش بعض القنوات ما تغيرت؟")
    assert "ما أقدر" in bulk_rename.diagnostic(None)
