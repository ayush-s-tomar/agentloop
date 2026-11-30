import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")


def test_feedback_link_and_framing_present():
    assert "issues/new" in HTML and "Send feedback" in HTML
    assert "regulation and markets" in HTML


def test_user_testing_doc_exists_with_log_table():
    doc = (ROOT / "docs" / "USER_TESTING.md").read_text(encoding="utf-8")
    assert "Outreach message" in doc and "| Date | Role |" in doc