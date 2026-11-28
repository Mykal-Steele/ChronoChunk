from src.help_menu import PRIVACY_URL, build_privacy_embed


def test_privacy_embed_has_policy_link_and_delete_commands():
    text = " ".join(f.value for f in build_privacy_embed().fields)
    assert PRIVACY_URL in text
    assert "/forget" in text and "/mydata" in text


def test_privacy_embed_says_what_is_and_is_not_saved_and_fits_discord():
    embed = build_privacy_embed()
    names = [f.name for f in embed.fields]
    assert any("What I save" in n for n in names) and "What I dont save" in names
    assert len(embed) <= 6000 and all(len(f.value) <= 1024 for f in embed.fields)
