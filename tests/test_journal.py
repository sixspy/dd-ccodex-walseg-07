def _login(client):
    client.post("/api/auth/login", json={"login": "walseg01", "password": "walseg01"})


def test_journal_seed_rows(client):
    _login(client)
    res = client.get("/api/journal/recent")
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) >= 1
    assert any(row["action"] == "seed_segment" for row in items)


def test_slotbook_discover(client):
    _login(client)
    res = client.get("/api/slotbook/faults")
    items = res.json()["items"]
    assert len(items) == 15
    wired = {item["slug"] for item in items if item["wired"]}
    assert wired == {"dual_header"}
    slugs = {item["slug"] for item in items}
    assert "torn_magic" in slugs
    assert "mix_read_quarantine" in slugs
    dual = next(item for item in items if item["slug"] == "dual_header")
    assert dual["policy"] == "first_wins_reject_late"
