"""Agent layer: deterministic tools, intent routing, guardrails, endpoints."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.database import get_db
from app.main import app
from app.models.application import Application, ApplicationStatusEvent
from app.models.contact import Contact
from app.models.interview import InterviewSession
from app.models.user import User
from app.services import agent_service, agent_tools, assistant_ai_service


@pytest.fixture(autouse=True)
def _no_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture()
def db(client):
    session = next(app.dependency_overrides[get_db]())
    yield session
    session.close()


def _user(db, email="agent@example.com", name="Test User"):
    user = User(email=email, hashed_password="x", full_name=name)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _application(db, user_id, company, status, days_ago=5, history=None, **kwargs):
    when = datetime.now(timezone.utc) - timedelta(days=days_ago)
    application = Application(
        user_id=user_id,
        company=company,
        role=kwargs.pop("role", "Software Engineer Intern"),
        date_applied=when.date().isoformat(),
        status=status,
        created_at=when,
        updated_at=when,
        **kwargs,
    )
    db.add(application)
    db.flush()
    for past_status in history or [status]:
        db.add(
            ApplicationStatusEvent(
                application_id=application.id,
                user_id=user_id,
                status=past_status,
                created_at=when,
            )
        )
    db.commit()
    db.refresh(application)
    return application


@pytest.fixture()
def seeded(db):
    user = _user(db)
    datadog = _application(
        db,
        user.id,
        "Datadog",
        "Technical Interview",
        days_ago=20,
        history=["Applied", "Recruiter Screen", "Technical Interview"],
        contact_person="Maya Chen",
    )
    _application(db, user.id, "Notion", "Applied", days_ago=30)  # stale
    _application(db, user.id, "Stripe", "Rejected", days_ago=40,
                 history=["Applied", "Online Assessment", "Rejected"])
    today = datetime.now(timezone.utc).date()
    db.add(
        Contact(
            user_id=user.id,
            name="Maya Chen",
            company="Datadog",
            role="University Recruiter",
            relationship_type="Recruiter",
            follow_up_date=(today - timedelta(days=2)).isoformat(),  # overdue
        )
    )
    db.add(
        InterviewSession(
            user_id=user.id,
            application_id=datadog.id,
            title="Datadog technical interview",
            interview_type="Technical",
            scheduled_date=(today + timedelta(days=3)).isoformat(),
            status="Scheduled",
        )
    )
    db.commit()
    return user


# ---------------------------------------------------------------- tools


def test_list_applications_filters_and_is_scoped(db, seeded):
    other = _user(db, "other@example.com")
    _application(db, other.id, "SecretCorp", "Offer")

    result = agent_tools.list_applications(db, seeded.id)
    companies = {a["company"] for a in result["data"]["applications"]}
    assert companies == {"Datadog", "Notion", "Stripe"}
    assert "Datadog" in result["summary"]

    by_status = agent_tools.list_applications(db, seeded.id, status="applied")
    assert [a["company"] for a in by_status["data"]["applications"]] == ["Notion"]

    by_company = agent_tools.list_applications(db, seeded.id, company="data")
    assert [a["company"] for a in by_company["data"]["applications"]] == ["Datadog"]


def test_summarize_pipeline_counts_conversion_and_stale(db, seeded):
    result = agent_tools.summarize_pipeline(db, seeded.id)
    data = result["data"]
    assert data["total"] == 3
    assert data["active"] == 2
    assert data["counts_by_stage"]["Technical Interview"] == 1
    assert data["counts_by_stage"]["Rejected"] == 1
    assert data["conversion"]["progressed_beyond_applied"] == 2
    assert data["conversion"]["reached_technical_or_later"] == 1
    stale = {a["company"] for a in data["stale_applications"]}
    assert stale == {"Datadog", "Notion"}  # both untouched 14+ days, still active
    assert "Pipeline: 3" in result["summary"]


def test_get_deadlines_includes_overdue_followups_and_interviews(db, seeded):
    result = agent_tools.get_deadlines(db, seeded.id, within_days=14)
    items = result["data"]["items"]
    kinds = {(i["type"], i["overdue"]) for i in items}
    assert ("contact_follow_up", True) in kinds
    assert ("interview", False) in kinds
    follow_up = next(i for i in items if i["type"] == "contact_follow_up")
    assert follow_up["contact_name"] == "Maya Chen"
    assert follow_up["days_until"] == -2
    assert "Maya Chen" in result["summary"]


def test_get_deadlines_uses_application_deadline_when_present(db, seeded):
    application = agent_tools.list_applications(db, seeded.id, company="Notion")["data"][
        "applications"
    ][0]
    if not hasattr(Application, "deadline"):
        pytest.skip("Application.deadline not landed yet; tool reads it defensively")
    row = db.get(Application, application["id"])
    row.deadline = (datetime.now(timezone.utc).date() + timedelta(days=5)).isoformat()
    db.commit()
    items = agent_tools.get_deadlines(db, seeded.id, within_days=14)["data"]["items"]
    assert any(
        i["type"] == "application_deadline" and i["company"] == "Notion" for i in items
    )


def test_draft_followup_uses_real_fields(db, seeded):
    result = agent_tools.draft_followup(db, seeded.id, company="Datadog")
    assert "error" not in result
    body = result["data"]["body"]
    assert body.startswith("Hi Maya,")
    assert "Software Engineer Intern" in body
    assert "Datadog" in body
    assert "Technical Interview" in body
    assert result["data"]["application"]["date_applied"] in body
    assert body.rstrip().endswith("Test User")
    assert result["data"]["contact"]["name"] == "Maya Chen"


def test_draft_followup_untracked_company_and_other_users_application(db, seeded):
    result = agent_tools.draft_followup(db, seeded.id, company="Google")
    assert result["error_type"] == "not_found"
    assert "not tracked" in result["error"]
    assert "Datadog" in result["tracked_companies"]

    other = _user(db, "other2@example.com")
    theirs = _application(db, other.id, "SecretCorp", "Offer")
    result = agent_tools.draft_followup(db, seeded.id, application_id=theirs.id)
    assert result["error_type"] == "not_found"


def test_suggest_next_actions_ranks_overdue_first(db, seeded):
    result = agent_tools.suggest_next_actions(db, seeded.id)
    actions = result["data"]["actions"]
    assert actions[0]["type"] == "overdue_follow_up"
    assert actions[0]["priority"] == 1
    types = [a["type"] for a in actions]
    assert "upcoming" in types  # the scheduled interview
    assert "stale_application" in types
    assert types.index("overdue_follow_up") < types.index("stale_application")


def test_dispatcher_validation_never_crashes(db, seeded):
    assert agent_tools.execute_tool(db, seeded.id, "nope", {})["error_type"] == "unknown_tool"
    assert (
        agent_tools.execute_tool(db, seeded.id, "get_deadlines", {"bogus": 1})["error_type"]
        == "validation"
    )
    assert (
        agent_tools.execute_tool(db, seeded.id, "get_deadlines", {"within_days": "soon"})[
            "error_type"
        ]
        == "validation"
    )
    assert (
        agent_tools.execute_tool(db, seeded.id, "get_deadlines", {"within_days": 0})["error_type"]
        == "validation"
    )
    assert (
        agent_tools.execute_tool(db, seeded.id, "get_deadlines", {"within_days": True})[
            "error_type"
        ]
        == "validation"
    )
    assert (
        agent_tools.execute_tool(db, seeded.id, "list_applications", "not-a-dict")["error_type"]
        == "validation"
    )
    ok = agent_tools.execute_tool(db, seeded.id, "summarize_pipeline", None)
    assert ok["data"]["total"] == 3


# ------------------------------------------------------- deterministic agent


@pytest.mark.parametrize(
    "message,intent",
    [
        ("How does my pipeline look?", "pipeline"),
        ("Summarize my pipeline", "pipeline"),
        ("What deadlines do I have in the next 14 days?", "deadlines"),
        ("What should I do next?", "next_actions"),
        ("What should I follow up on this week?", "next_actions"),
        ("Show my Technical Interview applications", "list_by_stage"),
        ("What's the status of my Datadog application?", "company_lookup"),
        ("Draft a follow-up for Datadog", "draft_followup"),
        ("List all my applications", "list_applications"),
        ("Hello there", "menu"),
    ],
)
def test_deterministic_intents(db, seeded, message, intent):
    reply = agent_service.get_reply(db, seeded.id, message)
    assert reply["mode"] == "deterministic"
    assert reply["intent"] == intent
    assert reply["content"]


def test_deterministic_answers_cite_real_records(db, seeded):
    reply = agent_service.get_reply(db, seeded.id, "How does my pipeline look?")
    assert "3 application(s)" in reply["content"]
    assert "Notion" in reply["content"]  # stale list cites it

    reply = agent_service.get_reply(db, seeded.id, "What's the status of my Datadog application?")
    assert "Technical Interview" in reply["content"]
    assert "Maya Chen" in reply["content"]


def test_guardrail_untracked_company_is_not_invented(db, seeded):
    reply = agent_service.get_reply(db, seeded.id, "What's the status of my Google application?")
    assert reply["intent"] == "not_tracked"
    assert "isn't tracked" in reply["content"]
    assert "Datadog" in reply["content"]  # lists what IS tracked
    # No fabricated status/date for Google.
    assert "Google —" not in reply["content"]
    assert "applied 20" not in reply["content"]

    reply = agent_service.get_reply(db, seeded.id, "Draft a follow-up for Google")
    assert "isn't tracked" in reply["content"]


# ---------------------------------------------------------------- endpoints


def test_chat_endpoint_without_api_key_is_deterministic(auth_client):
    auth_client.post(
        "/applications",
        json={
            "company": "Datadog",
            "role": "Software Engineer Intern",
            "date_applied": "2026-08-01",
            "status": "Technical Interview",
        },
    )
    response = auth_client.post(
        "/assistant/messages", json={"content": "Summarize my pipeline"}
    )
    assert response.status_code == 201
    body = response.json()
    assert body["mode"] == "deterministic"
    assert "isn't configured" not in body["content"]
    assert "Pipeline: 1" in body["content"]


def test_demo_account_can_use_deterministic_chat(client):
    assert client.post("/auth/demo").status_code == 201
    response = client.post(
        "/assistant/messages", json={"content": "What should I do next?"}
    )
    assert response.status_code == 201
    body = response.json()
    assert body["mode"] == "deterministic"
    assert body["content"]


def test_tools_endpoints(auth_client):
    # auth_client shares the underlying client; drop its session cookie to
    # check the endpoint requires auth, then sign back in.
    auth_client.cookies.clear()
    assert auth_client.get("/assistant/tools").status_code == 401
    auth_client.post(
        "/auth/login",
        json={"email": "student@example.com", "password": "password123"},
    )

    tools = auth_client.get("/assistant/tools")
    assert tools.status_code == 200
    names = {t["name"] for t in tools.json()["tools"]}
    assert names == {
        "list_applications",
        "get_deadlines",
        "summarize_pipeline",
        "draft_followup",
        "suggest_next_actions",
        "get_roadmap_progress",
        "get_visa_news",
    }

    auth_client.post(
        "/applications",
        json={
            "company": "Datadog",
            "role": "Software Engineer Intern",
            "date_applied": "2026-08-01",
            "status": "Applied",
        },
    )
    result = auth_client.post("/assistant/tools/summarize_pipeline", json={})
    assert result.status_code == 200
    assert result.json()["data"]["total"] == 1

    assert auth_client.post("/assistant/tools/nope", json={}).status_code == 404
    bad = auth_client.post("/assistant/tools/get_deadlines", json={"within_days": "soon"})
    assert bad.status_code == 400
    assert bad.json()["error_type"] == "validation"


# ------------------------------------------------------------ LLM tool loop


def test_llm_path_executes_tools_server_side(db, seeded, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return SimpleNamespace(
                stop_reason="tool_use",
                content=[
                    SimpleNamespace(
                        type="tool_use",
                        id="toolu_1",
                        name="summarize_pipeline",
                        input={},
                    )
                ],
            )
        return SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text="Your pipeline has 3 applications.")],
        )

    fake_client = SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setattr(assistant_ai_service.anthropic, "Anthropic", lambda: fake_client)

    history = [SimpleNamespace(role="user", content="How does my pipeline look?")]
    reply = assistant_ai_service.get_reply(db, seeded.id, "snapshot", history)
    assert reply == "Your pipeline has 3 applications."
    assert calls[0]["tools"] == agent_tools.TOOL_SCHEMAS
    # The tool actually ran against the seeded data and its result was sent back.
    tool_result = calls[1]["messages"][-1]["content"][0]
    assert tool_result["type"] == "tool_result"
    assert "Datadog" in tool_result["content"] or '"total": 3' in tool_result["content"]


def test_llm_path_returns_none_without_key(db, seeded):
    assert assistant_ai_service.is_configured() is False
    assert assistant_ai_service.get_reply(db, seeded.id, "snapshot", []) is None
