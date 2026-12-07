from tests.conftest import fake_receipt, token

T = token("treasurer@umd.edu", "Tess Treasurer")
M = token("member@umd.edu", "Maya Member")
X = token("outsider@umd.edu", "Olly Outsider")


def bootstrap(client):
    org = client.post("/orgs", json={"name": "Robotics Club"}, headers=T).json()
    code = org["org"]["invite_code"]
    assert client.post("/orgs/join", json={"invite_code": code}, headers=M).status_code == 200
    return code


def submit(client, body=None, **form):
    data = {"purpose": "Pizza for general body meeting", "event": "GBM", "amount_claimed": "44.00", "attendees": "4"}
    data.update(form)
    return client.post("/requests", data=data, files={"file": ("r.png", body or fake_receipt(), "image/png")},
                       headers=M)


def test_health(client):
    assert client.get("/health").json()["db"] is True


def test_auth_required(client):
    assert client.get("/me").status_code == 401
    assert client.get("/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_full_flow(client):
    bootstrap(client)
    r = submit(client)
    assert r.status_code == 200, r.text
    rid = r.json()["id"]

    inbox = client.get("/requests?status=ready", headers=T).json()
    assert [x["id"] for x in inbox] == [rid]
    assert inbox[0]["recommendation"] == "approve"

    detail = client.get(f"/requests/{rid}", headers=T).json()
    assert detail["extraction"]["fields"]["vendor"] == "Pizza Palace"
    assert detail["agent_run"]["category"] == "Events & Food"
    assert all(c["status"] != "fail" for c in detail["agent_run"]["checks"])
    assert client.get(f"/requests/{rid}/receipt", headers=T).content.startswith(b"\x89PNG")

    # members cannot decide, and don't see agent internals
    assert client.post(f"/requests/{rid}/decision", json={"decision": "approve"}, headers=M).status_code == 403
    assert "agent_run" not in client.get(f"/requests/{rid}", headers=M).json()

    d = client.post(f"/requests/{rid}/decision", json={"decision": "approve", "review_seconds": 42,
                                                       "reply_text": "Approved, thanks!"}, headers=T).json()
    assert d["agreed_with_agent"] is True and d["reply_edited"] is True
    assert client.get(f"/requests/{rid}", headers=M).json()["reply"] == "Approved, thanks!"

    budgets = {b["category"]: b for b in client.get("/org/budgets", headers=T).json()}
    assert budgets["Events & Food"]["spent"] == 44.0

    assert client.post(f"/requests/{rid}/mark-paid", headers=T).json()["status"] == "paid"
    csv = client.get("/export.csv", headers=T).text
    assert "Pizza Palace" in csv and "44.00" in csv
    m = client.get("/org/metrics", headers=T).json()
    assert m["agreement_rate"] == 1.0 and m["median_review_seconds"] == 42


def test_duplicate_and_alcohol_are_not_approved(client):
    bootstrap(client)
    first = submit(client).json()["id"]
    client.post(f"/requests/{first}/decision", json={"decision": "approve"}, headers=T)
    dup = submit(client).json()["id"]
    run = client.get(f"/requests/{dup}", headers=T).json()["agent_run"]
    assert run["decision"] == "reject"
    assert any(c["id"] == "duplicate" and c["status"] == "fail" for c in run["checks"])

    beer = fake_receipt(vendor="Liquor Barn", receipt_number="Z9",
                        line_items=[{"description": "beer", "amount": 40.0, "item_type": "alcohol"}])
    rid = submit(client, body=beer).json()["id"]
    assert client.get(f"/requests/{rid}", headers=T).json()["agent_run"]["decision"] == "reject"


def test_bad_extraction_goes_to_treasurer_then_manual_fix(client):
    bootstrap(client)
    from tests.conftest import PNG
    rid = submit(client, body=PNG + b"garbage").json()["id"]
    detail = client.get(f"/requests/{rid}", headers=T).json()
    assert detail["status"] == "needs_review" and detail["extraction"]["attempts"] == 2
    fields = {"vendor": "Target", "date": "2026-11-20", "subtotal": 40.0, "tax": 4.0, "total": 44.0,
              "line_items": [{"description": "markers", "amount": 40.0, "item_type": "supplies"}]}
    fixed = client.put(f"/requests/{rid}/extraction", json=fields, headers=T).json()
    assert fixed["status"] == "ready" and fixed["agent_run"]["decision"] is not None


def test_org_isolation(client):
    bootstrap(client)
    rid = submit(client).json()["id"]
    client.post("/orgs", json={"name": "Other Org"}, headers=X)
    assert client.get(f"/requests/{rid}", headers=X).status_code == 404
    assert client.get("/requests", headers=X).json() == []
    assert client.post(f"/requests/{rid}/decision", json={"decision": "approve"}, headers=X).status_code == 404


def test_rules_validation_and_upload_type(client):
    bootstrap(client)
    bad = client.put("/org/rules", json=[{"rule_type": "food_cap_per_attendee", "params": {"max_per_person": -1}}],
                     headers=T)
    assert bad.status_code == 422
    ok = client.put("/org/rules", json=[{"rule_type": "banned_item_types", "params": {"types": ["Alcohol"]}}], headers=T)
    assert ok.json()[0]["params"]["types"] == ["alcohol"]
    r = client.post("/requests", data={"purpose": "x stuff", "amount_claimed": "5"},
                    files={"file": ("a.txt", b"hello", "text/plain")}, headers=M)
    assert r.status_code == 415


def test_member_delete(client):
    bootstrap(client)
    rid = submit(client).json()["id"]
    assert client.delete(f"/requests/{rid}", headers=M).json()["deleted"]
    assert client.get(f"/requests/{rid}", headers=T).status_code == 404
