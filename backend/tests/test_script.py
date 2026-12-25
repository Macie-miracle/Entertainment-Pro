from app.services.script import Turn, apply_pronunciations, parse_turns, speakers_in, split_text


def test_speakers_need_brackets_or_the_cast():
    text = "[Sokha]: Hello.\nHow are you?\nDara: Fine.\nNote: keep this."
    assert speakers_in(text) == ["Sokha"]
    assert parse_turns(text, ["Sokha", "Dara"]) == [
        Turn("Sokha", "Hello.\nHow are you?"),
        Turn("Dara", "Fine.\nNote: keep this."),
    ]
    # An uncast name is still a label, not something to read out.
    assert parse_turns("[Sokha]: Hello.\n[laughs] Yes.", []) == [Turn("Sokha", "Hello.\n[laughs] Yes.")]
    assert parse_turns("Note: one.", []) == [Turn(None, "Note: one.")]


def test_split_keeps_every_word_and_the_limit():
    text = "One two three. " * 40 + "x" * 95 + " end, " + "word " * 60
    chunks = split_text(text, 80)
    assert max(map(len, chunks)) <= 80
    assert "".join("".join(chunks).split()) == "".join(text.split())


def test_split_understands_khmer_and_chinese_sentences():
    assert split_text("សួស្តី។ខ្ញុំឈ្មោះសុខា។", 16) == ["សួស្តី។", "ខ្ញុំឈ្មោះសុខា។"]
    assert split_text("早上好。欢迎你！", 5) == ["早上好。", "欢迎你！"]


def test_khmer_is_never_cut_inside_a_syllable():
    text = "ខ្ញុំស្រឡាញ់ប្រទេសកម្ពុជា" * 12
    chunks = split_text(text, 50)
    assert "".join(chunks) == text
    for c in chunks:
        assert not "\u17b4" <= c[0] <= "\u17d3" and c[-1] != "\u17d2"


def test_punctuation_only_is_dropped():
    assert split_text("... !!! —", 50) == []


def test_pronunciations_match_whole_words_once():
    rules = [("AI", "A I"), ("KHQR", "K H Q R"), ("ភ្នំពេញ", "ភ្នំ ពេញ"), ("A I", "wrong")]
    assert apply_pronunciations("AI said ai, not PAID. KHQR ភ្នំពេញ", rules) == "A I said A I, not PAID. K H Q R ភ្នំ ពេញ"
