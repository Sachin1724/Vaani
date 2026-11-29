import pytest

from vaani import voice_studio_dashboard as vsd


def test_signup_login_and_password_change(tmp_path):
    store = tmp_path / "users.json"
    u = vsd.create_user("Asha", "Asha@Studio.in", "first-pass", path=store)
    assert u["email"] == "asha@studio.in" and "hash" not in u

    with pytest.raises(ValueError):
        vsd.create_user("Asha 2", "asha@studio.in", "another-pass", path=store)
    with pytest.raises(ValueError):
        vsd.create_user("Short", "s@studio.in", "short", path=store)

    assert vsd.verify_user("ASHA@studio.in", "first-pass", path=store)["name"] == "Asha"
    assert vsd.verify_user("asha@studio.in", "wrong-pass", path=store) is None
    assert vsd.verify_user("nobody@studio.in", "first-pass", path=store) is None

    with pytest.raises(ValueError):
        vsd.change_password("asha@studio.in", "wrong-pass", "second-pass", path=store)
    vsd.change_password("asha@studio.in", "first-pass", "second-pass", path=store)
    assert vsd.verify_user("asha@studio.in", "first-pass", path=store) is None
    assert vsd.verify_user("asha@studio.in", "second-pass", path=store)
