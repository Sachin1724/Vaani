import pytest

from vaani import voice_studio_dashboard as vsd


def test_credit_lifecycle_and_monthly_refill(tmp_path):
    store = tmp_path / "credits.json"
    t0 = 1_700_000_000.0

    s = vsd.get_credit_status(now=t0, path=store)
    assert s["free_remaining"] == 5
    assert s["paid_credits"] == 0
    assert s["total_available"] == 5

    # Consume all 5 free paragraphs
    for i in range(5):
        ok, code, _, _ = vsd.validate_generation_request("ନମସ୍କାର Vaani", now=t0, path=store)
        assert ok and code == 200
        s = vsd.consume_credit(now=t0, path=store)
        assert s["free_remaining"] == 4 - i

    ok, code, msg, _ = vsd.validate_generation_request("ନମସ୍କାର", now=t0, path=store)
    assert not ok and code == 402
    assert "₹20" in msg

    # Top up ₹20 for +5 paid credits
    s = vsd.add_topup_credits(packs=1, now=t0, path=store)
    assert s["paid_credits"] == 5
    assert s["total_available"] == 5

    # Consume 2 paid credits
    vsd.consume_credit(now=t0, path=store)
    s = vsd.consume_credit(now=t0, path=store)
    assert s["paid_credits"] == 3

    # Advance 31 days -> free quota refills to 5 while paid credits (3) are preserved
    t1 = t0 + 31 * 86400
    s = vsd.get_credit_status(now=t1, path=store)
    assert s["free_remaining"] == 5
    assert s["paid_credits"] == 3
    assert s["total_available"] == 8


def test_paragraph_char_limit_enforced(tmp_path):
    store = tmp_path / "credits.json"
    t0 = 1_700_000_000.0
    too_long = "a" * (vsd.MAX_PARAGRAPH_CHARS + 1)
    ok, code, msg, _ = vsd.validate_generation_request(too_long, now=t0, path=store)
    assert not ok and code == 400
    assert str(vsd.MAX_PARAGRAPH_CHARS) in msg


def test_parse_expression_segments():
    segs = vsd.parse_expression_segments("ଆରେ ଭାଇ! [laughs] କେନ୍ତା ଅଛ? [short pause] ଭଲ ଅଛେ [chuckles] [laughs warmly]")
    assert segs == [
        ("speech", "ଆରେ ଭାଇ!"),
        ("tag", "laugh"),
        ("speech", "କେନ୍ତା ଅଛ?"),
        ("tag", "short_pause"),
        ("speech", "ଭଲ ଅଛେ"),
        ("tag", "chuckle"),
        ("tag", "laugh"),
    ]


def test_mood_tags_and_reactive_detection():
    segs = vsd.parse_expression_segments("[excited] ଜୁହାର୍! [sad] ଆଜି ମନ ଟିକେ ଖରାପ। [surprised] ସତରେ!? [happy] ବହୁତ ଭଲ [funny] ମଜା କଥା")
    assert segs == [
        ("mood", "excited"), ("speech", "ଜୁହାର୍!"),
        ("mood", "sad"), ("speech", "ଆଜି ମନ ଟିକେ ଖରାପ।"),
        ("mood", "surprised"), ("speech", "ସତରେ!?"),
        ("mood", "happy"), ("speech", "ବହୁତ ଭଲ"),
        ("mood", "funny"), ("speech", "ମଜା କଥା"),
    ]
    assert vsd.detect_sentence_mood("ଆରେ ଭାଇ!") == "excited"
    assert vsd.detect_sentence_mood("ସତରେ!?") == "surprised"
    assert vsd.detect_sentence_mood("ବହୁତ ଦୁଃଖ ଲାଗୁଛେ...") == "sad"


def test_plagiarism_free_command_matching():
    from vaani.engine.local_llm import edit_command, PLAGIARISM_FREE_SYSTEM, normalize_indian_elongations
    assert edit_command("make it plagiarism free") == "make it plagiarism free"
    assert edit_command("paraphrase this") == "paraphrase this"
    assert "plagiarism-free" in PLAGIARISM_FREE_SYSTEM
    assert normalize_indian_elongations("join the meeeting on screeen and pleeease beleeve me") == "join the meeting on screen and please believe me"
    assert normalize_indian_elongations("meet the refree and commitee") == "meet the referee and committee"


def test_auto_learn_collection_and_retrain_threshold(tmp_path):
    from vaani.engine.auto_learn import mark_retrained, record_correction, should_auto_retrain

    jp = tmp_path / "auto_learned.jsonl"
    sp = tmp_path / "state.json"

    r1 = record_correction("take a sit", "Take a seat.", threshold=2, jsonl_path=jp, state_path=sp)
    assert r1["recorded"] and r1["pending_count"] == 1 and not r1["should_retrain"]

    # Duplicate correction is ignored
    r_dup = record_correction("take a sit", "Take a seat.", threshold=2, jsonl_path=jp, state_path=sp)
    assert not r_dup["recorded"] and r_dup["pending_count"] == 1

    r2 = record_correction("meeeting at 5", "Meeting at 5.", threshold=2, jsonl_path=jp, state_path=sp)
    assert r2["recorded"] and r2["pending_count"] == 2 and r2["should_retrain"]
    assert should_auto_retrain(threshold=2, state_path=sp)
    assert len(jp.read_text(encoding="utf-8").splitlines()) == 4  # 2 pairs x 2 prompt styles

    mark_retrained(state_path=sp)
    assert not should_auto_retrain(threshold=2, state_path=sp)


def test_post_update_changelog_triggers_once():
    from vaani.main import check_post_update_changelog

    class _Cfg(dict):
        def get(self, k, d=""):
            return super().get(k, d)
        def set(self, k, v):
            self[k] = v

    fresh = _Cfg()
    assert not check_post_update_changelog(fresh, "1.7.1")
    assert fresh["last_seen_version"] == "1.7.1"

    upgraded = _Cfg(last_seen_version="1.7.0")
    assert check_post_update_changelog(upgraded, "1.7.1") is True
    assert not check_post_update_changelog(upgraded, "1.7.1")








def test_named_pack_adds_exact_paragraphs(tmp_path):
    store = tmp_path / "credits.json"
    t0 = 1_700_000_000.0
    added, _ = vsd.TOPUP_PACKS["popular"]
    s = vsd.add_topup_credits(paragraphs=added, now=t0, path=store)
    assert s["paid_credits"] == 50
