import re

from sqlalchemy.orm import Session

from app.models import Category, ProviderPolicy, Setting
from app.services.librarian import DEFAULT_SYSTEM_RULES
from app.services.policy import POLICY_PRESETS
from app.services.profiles import sync_profiles_to_db


DEFAULT_CATEGORIES = [
    ("Sales and Outreach", "briefcase", "#d97706"),
    ("Marketing and Content", "megaphone", "#0d9488"),
    ("SEO, AEO and GEO", "globe", "#2563eb"),
    ("Email", "mail", "#7c3aed"),
    ("Social Media", "share-2", "#db2777"),
    ("Coding and Development", "terminal", "#16a34a"),
    ("Agents and Automation", "cpu", "#ea580c"),
    ("Research and Analysis", "search", "#0284c7"),
    ("Business Operations", "sliders", "#4f46e5"),
    ("Writing and Editing", "pen-tool", "#059669"),
    ("Design and UI", "layout", "#e11d48"),
    ("Teaching and Training", "book-open", "#9333ea"),
    ("Prompt Systems (multi-step chains)", "git-merge", "#d97706"),
    ("Personal", "user", "#64748b"),
    ("Inbox", "inbox", "#f59e0b"),
]


def seed_database(db: Session, owner_id: str | None = None) -> None:
    """Initialize library structure and settings without adding sample content."""
    initialized = db.query(Setting).filter(Setting.key == "default_categories_initialized").first()
    for idx, (name, icon, color) in enumerate(DEFAULT_CATEGORIES):
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if initialized and slug != "inbox":
            continue
        if not db.query(Category).filter(Category.slug == slug).first():
            db.add(Category(owner_id=owner_id, name=name, slug=slug, sort_order=idx,
                            icon=icon, color=color, is_system=slug == "inbox"))
    if not initialized:
        db.add(Setting(owner_id=owner_id, key="default_categories_initialized", value={"enabled": True}, version=1))

    default_settings = {
        "llm_behavior_rules": {"rules_text": DEFAULT_SYSTEM_RULES},
        "local_only_mode": {"enabled": False},
        "auto_file": {"auto_apply": False, "confidence_threshold": 0.85},
        "duplicate_detection": {"similarity_threshold": 0.92},
        "writing_rules": {"no_em_dashes": True, "active_voice": True},
    }
    for key, value in default_settings.items():
        if not db.query(Setting).filter(Setting.key == key).first():
            db.add(Setting(owner_id=owner_id, key=key, value=value, version=1))

    for key, spec in POLICY_PRESETS.items():
        if not db.query(ProviderPolicy).filter(ProviderPolicy.name == spec["name"]).first():
            db.add(ProviderPolicy(owner_id=owner_id, name=spec["name"], mode=spec["mode"],
                                  is_active=key == "all_providers", rules=spec["rules"]))

    sync_profiles_to_db(db)
    db.commit()
