import os
from pathlib import Path
import pytest

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test_agent_eval.db")
os.environ["MASTER_KEY"] = "test-master-secret-key-for-agent-eval"

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.services.librarian import _heuristic_auto_file  # noqa: E402
from app.services.seed import seed_database  # noqa: E402


EVAL_PROMPTS: list[tuple[str, str]] = [
    # 1. Sales and Outreach
    ("Write a cold email to a SaaS VP of Sales addressing budget objection and booking a discovery call.", "Sales and Outreach"),
    ("Draft a 3-step outbound prospect outreach sequence to close enterprise pipeline leads.", "Sales and Outreach"),
    # 2. Marketing and Content
    ("Create a landing page value proposition and blog campaign calendar for our new product launch.", "Marketing and Content"),
    ("Write persuasive brand copywriting for a B2B marketing campaign.", "Marketing and Content"),
    # 3. SEO, AEO and GEO
    ("Optimize this article for SEO keyword density, SERP snippets, backlink outreach, and FAQ schema markup for AEO and GEO.", "SEO, AEO and GEO"),
    ("Write a meta description and search engine optimization audit for our service pages.", "SEO, AEO and GEO"),
    # 4. Email
    ("Write 5 high-open-rate subject lines and a newsletter reply to an inbox inquiry.", "Email"),
    ("Draft a polite follow-up email starting with Dear [CLIENT_NAME] for our weekly newsletter.", "Email"),
    # 5. Social Media
    ("Write a viral LinkedIn post and Twitter thread hook for a 5-slide Instagram carousel.", "Social Media"),
    ("Create a TikTok video script hook and social post for our founder.", "Social Media"),
    # 6. Coding and Development
    ("Refactor this Python FastAPI SQL query and write pytest unit tests for the TypeScript React API bug.", "Coding and Development"),
    ("Debug this Docker container build error and optimize the Python function.", "Coding and Development"),
    # 7. Agents and Automation
    ("Design a system prompt for an autonomous MCP agent with tool call guardrails and n8n webhook automation.", "Agents and Automation"),
    ("Build a Zapier workflow and autonomous agent loop for ticket triage.", "Agents and Automation"),
    # 8. Research and Analysis
    ("Analyze and synthesize this competitor report as a data analyst and evaluate the market trends.", "Research and Analysis"),
    ("Compare three literature sources and produce an executive research analysis.", "Research and Analysis"),
    # 9. Business Operations
    ("Draft a Standard Operating Procedure (SOP) for quarterly KPI review, vendor onboarding, and hiring operations.", "Business Operations"),
    ("Summarize these operations meeting notes into quarterly KPI action items.", "Business Operations"),
    # 10. Writing and Editing
    ("Proofread and rewrite this cover letter and resume to improve grammar, tone, and active voice style.", "Writing and Editing"),
    ("Act as a senior editor to polish this essay for clarity and grammar.", "Writing and Editing"),
    # 11. Design and UI
    ("Audit this Figma UI component wireframe for WCAG accessibility contrast and CSS layout.", "Design and UI"),
    ("Create a UX color palette and accessible UI component specification.", "Design and UI"),
    # 12. Teaching and Training
    ("Create a 4-week student curriculum, lesson plan, flashcard deck, and quiz to explain like I'm 12.", "Teaching and Training"),
    ("Act as a patient tutor to build a training quiz for new students.", "Teaching and Training"),
    # 13. Prompt Systems (multi-step chains)
    ("Step 1 of a Lego Brick multi-step chain: define the handoff output passed to Stage 1.", "Prompt Systems (multi-step chains)"),
    ("Create a multi-step prompt chain with explicit handoff notes between Step 1 and Step 2.", "Prompt Systems (multi-step chains)"),
    # 14. Personal
    ("Build a weekly workout routine, healthy meal plan, and personal travel budget.", "Personal"),
    ("Create a daily gratitude journal and habit tracker for my personal goals.", "Personal"),
    # 15. Mixed / Additional
    ("Write a cold email outreach script to handle pricing objections from a prospect.", "Sales and Outreach"),
    ("Refactor this SQL database migration and write unit tests for the Python API.", "Coding and Development"),
]


@pytest.fixture(scope="module")
def seeded_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    seed_database(db)
    yield db
    db.close()
    engine.dispose()
    db_file = Path("./test_agent_eval.db")
    if db_file.exists():
        try:
            db_file.unlink()
        except OSError:
            pass


def test_agent_eval_30_prompts_accuracy(seeded_db):
    assert len(EVAL_PROMPTS) == 30
    correct = 0
    misses: list[tuple[str, str, str]] = []
    for text, expected_cat in EVAL_PROMPTS:
        sug = _heuristic_auto_file(seeded_db, text)
        if sug["category"] == expected_cat:
            correct += 1
        else:
            misses.append((text[:50], expected_cat, sug["category"]))

    accuracy = correct / len(EVAL_PROMPTS)
    assert accuracy >= 0.80, f"Agent eval accuracy {accuracy:.1%} < 80%. Misses: {misses}"
