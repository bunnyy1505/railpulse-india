from fastapi.testclient import TestClient

from app.main import create_app
from app.services.policy import BOARDING, RULES, policy_answer


def test_guidance_has_reviewed_links_and_skips_train_provider(monkeypatch):
    monkeypatch.setenv("RAIL_PROVIDER", "demo")
    with TestClient(create_app()) as client:
        for prompt, url, term in [
            ("Can I change my boarding point?", BOARDING, "eligible"),
            ("Refund if 12952 is late?", RULES, "section 6"),
            ("Payment debited but no ticket issued", RULES, "transaction"),
            ("How to cancel an e-ticket?", RULES, "TDR"),
        ]:
            res = client.post("/api/ask", json={"question": prompt}).json()
            assert res["policy_url"] == url and term in res["answer"]
        assert client.app.state.rail_service.upstream_calls == 0


def test_hindi_and_normal_status_intents():
    assert "समय" in policy_answer("बोर्डिंग स्टेशन कैसे बदलें", "hi").answer
    assert policy_answer("Is 12952 cancelled?", "en") is None
    assert policy_answer("How late is 12952?", "en") is None
