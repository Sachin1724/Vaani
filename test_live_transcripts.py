from database import Database, LIVE_APP


def test_live_captions_split_from_meeting_notes():
    db = Database(":memory:")
    db.add_meeting_note("call", "Zoom", "raw", "notes", 60)
    db.add_meeting_note("live", LIVE_APP, "live text", "notes", 60, "x.srt")
    assert [n["app_name"] for n in db.get_meeting_notes()] == ["Zoom"]
    live = db.get_live_transcripts()
    assert len(live) == 1 and live[0]["srt_path"] == "x.srt"
