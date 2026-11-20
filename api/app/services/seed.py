import re
from sqlalchemy.orm import Session
from app.models import (
    Category,
    Chain,
    ChainStep,
    Prompt,
    PromptVersion,
    ProviderPolicy,
    Setting,
    Variable,
    VariablePreset,
)
from app.services.librarian import DEFAULT_SYSTEM_RULES, deterministic_text_embedding
from app.services.policy import POLICY_PRESETS
from app.services.profiles import sync_profiles_to_db
from app.services.variables import extract_variables


DEFAULT_CATEGORIES: list[tuple[str, str, str, bool]] = [
    ("Sales and Outreach", "briefcase", "#d97706", False),
    ("Marketing and Content", "megaphone", "#0d9488", False),
    ("SEO, AEO and GEO", "globe", "#2563eb", False),
    ("Email", "mail", "#7c3aed", False),
    ("Social Media", "share-2", "#db2777", False),
    ("Coding and Development", "terminal", "#16a34a", False),
    ("Agents and Automation", "cpu", "#ea580c", False),
    ("Research and Analysis", "search", "#0284c7", False),
    ("Business Operations", "sliders", "#4f46e5", False),
    ("Writing and Editing", "pen-tool", "#059669", False),
    ("Design and UI", "layout", "#e11d48", False),
    ("Teaching and Training", "book-open", "#9333ea", False),
    ("Prompt Systems (multi-step chains)", "git-merge", "#d97706", False),
    ("Personal", "user", "#64748b", False),
    ("Inbox", "inbox", "#f59e0b", True),
]


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def seed_database(db: Session, owner_id: str | None = None) -> None:
    """
    Idempotently seeds:
    1. All 15 Default Categories from Section 5
    2. Default settings (LLM behavior rules, Local Only Mode, Auto-File confidence threshold)
    3. Default Provider Policies ("All providers" active, "US frontier only", "Local only")
    4. Model Profiles cache from /model-profiles/*.yaml
    5. The two 4-step Lego Brick Content Systems ("Home Services" and "The Contractors Friend")
    """
    # 1. Categories
    cat_by_name: dict[str, Category] = {}
    for idx, (name, icon, color, is_sys) in enumerate(DEFAULT_CATEGORIES):
        slug = _slugify(name)
        existing = db.query(Category).filter(Category.slug == slug).first()
        if not existing:
            existing = Category(
                owner_id=owner_id,
                name=name,
                slug=slug,
                sort_order=idx,
                icon=icon,
                color=color,
                is_system=is_sys,
            )
            db.add(existing)
            db.flush()
        cat_by_name[name] = existing

    # 2. Settings
    default_settings = {
        "llm_behavior_rules": {"rules_text": DEFAULT_SYSTEM_RULES},
        "local_only_mode": {"enabled": False},
        "auto_file": {"auto_apply": False, "confidence_threshold": 0.85},
        "duplicate_detection": {"similarity_threshold": 0.92},
        "writing_rules": {"no_em_dashes": True, "active_voice": True},
    }
    for k, val in default_settings.items():
        if not db.query(Setting).filter(Setting.key == k).first():
            db.add(Setting(owner_id=owner_id, key=k, value=val, version=1))

    # 3. Provider Policies
    for key, spec in POLICY_PRESETS.items():
        if not db.query(ProviderPolicy).filter(ProviderPolicy.name == spec["name"]).first():
            db.add(
                ProviderPolicy(
                    owner_id=owner_id,
                    name=spec["name"],
                    mode=spec["mode"],
                    is_active=(key == "all_providers"),
                    rules=spec["rules"],
                )
            )

    # 4. Sync YAML Model Profiles
    sync_profiles_to_db(db)

    # 5. Seed Preset ("TCF Profile")
    if not db.query(VariablePreset).filter(VariablePreset.name == "TCF Profile").first():
        db.add(
            VariablePreset(
                owner_id=owner_id,
                name="TCF Profile",
                description="Default fill-in preset for The Contractors Friend and Home Services workflows",
                values={
                    "TRADE_NICHE": "Residential HVAC & Plumbing",
                    "CITY_OR_SERVICE_AREA": "Austin, TX",
                    "COMPANY_NAME": "Apex Home Comfort",
                    "PRIMARY_OFFER": "Same-Day Diagnostic & Upfront Flat-Rate Repair",
                },
            )
        )

    # 6. Seed the two 4-step Lego Brick Content Systems
    chains_cat = cat_by_name["Prompt Systems (multi-step chains)"]
    seed_chains_spec = [
        {
            "name": "Lego Brick System: Home Services Content Engine",
            "description": "4-step modular content system for local home service businesses: Atom Extraction -> Service Page Blueprint -> AEO/GEO FAQ Builder -> Multi-Channel Distribution.",
            "steps": [
                {
                    "title": "Home Services Step 1: Customer Call & Review Atom Extraction",
                    "summary": "Extracts core customer pain points, seasonal triggers, and trust phrases from raw technician notes or customer reviews.",
                    "sections": {
                        "Role": "Act as a Senior Home Services Market Researcher specializing in [TRADE_NICHE] in [CITY_OR_SERVICE_AREA].",
                        "Context": "We are building high-converting local service content for [COMPANY_NAME]. Raw customer language outperforms generic marketing copy.",
                        "Task": "Analyze the provided raw transcripts, technician notes, or customer reviews and extract 10 distinct Content Atoms: 3 urgent homeowner symptoms, 3 price/trust objections, 2 seasonal triggers, and 2 exact customer quotes.",
                        "Inputs": "Trade Niche: [TRADE_NICHE]\nService Area: [CITY_OR_SERVICE_AREA]\nRaw Customer Data:\n[RAW_CUSTOMER_NOTES]",
                        "Constraints": "- Use active voice and plain language.\n- Do not use em dashes or en dashes. Use periods and commas.\n- Never invent facts or quotes not grounded in the input.",
                        "Output": "Return a numbered Markdown table of the 10 Content Atoms with columns: Atom ID, Category, Homeowner Phrase, and Technical Root Cause.",
                    },
                    "handoff_note": "Pass the numbered Content Atoms table from Step 1 into [EXTRACTED_ATOMS] in Step 2.",
                },
                {
                    "title": "Home Services Step 2: Local Service & Offer Blueprint",
                    "summary": "Transforms extracted customer atoms into a high-trust local service landing page for a specific city and trade.",
                    "sections": {
                        "Role": "Act as a Direct-Response Local Service Copywriter for [COMPANY_NAME].",
                        "Context": "Homeowners in [CITY_OR_SERVICE_AREA] searching for [TRADE_NICHE] need immediate clarity on symptoms, upfront pricing, and rapid dispatch.",
                        "Task": "Using the Content Atoms from Step 1, write a complete local service page featuring an urgent symptom checklist, our [PRIMARY_OFFER], a step-by-step repair process, and concrete trust guarantees.",
                        "Inputs": "Company: [COMPANY_NAME]\nCity: [CITY_OR_SERVICE_AREA]\nPrimary Offer: [PRIMARY_OFFER]\nContent Atoms:\n[EXTRACTED_ATOMS]",
                        "Constraints": "- No filler phrases or overused AI wording.\n- No em dashes or en dashes.\n- Keep paragraphs under 3 sentences for mobile readers.",
                        "Output": "Return structured Markdown with clear H1, H2, and H3 headings and conversion callouts.",
                    },
                    "handoff_note": "Pass the completed Service Page draft into [SERVICE_PAGE_DRAFT] in Step 3.",
                },
                {
                    "title": "Home Services Step 3: AEO & GEO Answer Block Builder",
                    "summary": "Generates direct-answer FAQ blocks and entity-rich summaries optimized for AI Answer Engines and local search.",
                    "sections": {
                        "Role": "Act as a Local SEO, AEO (Answer Engine Optimization), and GEO (Generative Engine Optimization) Architect.",
                        "Context": "AI search engines and voice assistants cite direct, factual 40-to-60-word answer blocks that pair local entities with homeowner questions.",
                        "Task": "From the Step 2 service page, create 6 high-intent homeowner questions and direct answer blocks for [TRADE_NICHE] in [CITY_OR_SERVICE_AREA], plus valid FAQPage JSON-LD schema.",
                        "Inputs": "Service Page Draft:\n[SERVICE_PAGE_DRAFT]\nCity: [CITY_OR_SERVICE_AREA]",
                        "Constraints": "- Every answer must begin with a direct 1-sentence conclusion.\n- No em dashes or en dashes.\n- Do not fabricate licensing numbers or statistics.",
                        "Output": "1. Six Q&A Markdown blocks (40-60 words each).\n2. Valid FAQPage JSON-LD script block.",
                    },
                    "handoff_note": "Pass both the Service Page and AEO Q&A blocks into [CORE_ASSET_BUNDLE] in Step 4.",
                },
                {
                    "title": "Home Services Step 4: Multi-Channel Local Distribution Pack",
                    "summary": "Repurposes the service blueprint and AEO answers into Google Business Profile updates, SMS follow-ups, and neighborhood posts.",
                    "sections": {
                        "Role": "Act as a Local Omnichannel Campaign Manager for [COMPANY_NAME].",
                        "Context": "Every core service asset is repurposed across Google Business Profile, customer email, and neighborhood social feeds.",
                        "Task": "Turn the Step 3 asset bundle into: 2 Google Business Profile posts, 1 homeowner seasonal maintenance email, and 1 Nextdoor/Facebook neighborhood tip post featuring [PRIMARY_OFFER].",
                        "Inputs": "Core Asset Bundle:\n[CORE_ASSET_BUNDLE]\nPrimary Offer: [PRIMARY_OFFER]",
                        "Constraints": "- Plain conversational US English.\n- No em dashes or en dashes.\n- Include one clear call to action per channel.",
                        "Output": "Return each channel asset in its own labeled Markdown section ready to copy and publish.",
                    },
                    "handoff_note": "Final step: copy each channel asset directly into your publishing schedule.",
                },
            ],
        },
        {
            "name": "Lego Brick System: The Contractors Friend (TCF)",
            "description": "4-step operational and advisory chain for residential & commercial contractors: Field Bottleneck Audit -> Flat-Rate Proposal SOP -> Crew & Subcontractor Briefing -> Client Closeout & Referral Loop.",
            "steps": [
                {
                    "title": "TCF Step 1: Contractor Field & Margin Bottleneck Audit",
                    "summary": "Diagnoses job-costing leaks, callback triggers, and scheduling bottlenecks from contractor job notes.",
                    "sections": {
                        "Role": "Act as a Senior Construction & Trade Operations Advisor for The Contractors Friend (TCF).",
                        "Context": "Contractors in [TRADE_NICHE] lose margin through unbilled change orders, vague scope definitions, and preventable callbacks.",
                        "Task": "Audit the contractor's raw job notes or operational challenges and identify the top 3 profit leaks, root causes, and immediate field fixes.",
                        "Inputs": "Trade Niche: [TRADE_NICHE]\nCompany: [COMPANY_NAME]\nField Notes & Job Challenges:\n[CONTRACTOR_FIELD_NOTES]",
                        "Constraints": "- Speak in practical field-tested contractor terms, no corporate jargon.\n- No em dashes or en dashes.",
                        "Output": "Return a 3-part Bottleneck Diagnostic Table with columns: Profit Leak, Field Root Cause, Dollar Impact Risk, and 48-Hour Fix.",
                    },
                    "handoff_note": "Pass the Bottleneck Diagnostic Table into [DIAGNOSTIC_AUDIT] in Step 2.",
                },
                {
                    "title": "TCF Step 2: Good-Better-Best Scope & Proposal Builder",
                    "summary": "Builds a crystal-clear 3-tier contractor proposal that protects margin and eliminates scope creep.",
                    "sections": {
                        "Role": "Act as a Commercial & Residential Estimating Strategist for The Contractors Friend.",
                        "Context": "Clear Good-Better-Best options with explicit exclusions increase average ticket size while preventing scope disputes.",
                        "Task": "Using the diagnostic audit from Step 1, write a 3-tier customer proposal template for [TRADE_NICHE] with scope inclusions, explicit exclusions, warranty terms, and change-order protection.",
                        "Inputs": "Diagnostic Audit:\n[DIAGNOSTIC_AUDIT]\nPrimary Offer: [PRIMARY_OFFER]",
                        "Constraints": "- Plain, unambiguous contract language.\n- No em dashes or en dashes.",
                        "Output": "Return a structured Markdown proposal with Tier 1 (Essential), Tier 2 (Recommended), Tier 3 (Complete System), and an Exclusions & Change Order clause.",
                    },
                    "handoff_note": "Pass the approved scope and proposal into [APPROVED_SCOPE] in Step 3.",
                },
                {
                    "title": "TCF Step 3: Crew Handoff & Jobsite Execution Checklist",
                    "summary": "Translates the sold proposal into a zero-ambiguity morning crew briefing and quality control checklist.",
                    "sections": {
                        "Role": "Act as a Field Superintendent and Quality Control Lead for [COMPANY_NAME].",
                        "Context": "Callbacks happen when the sales estimate does not match what the install crew sees on the morning dispatch sheet.",
                        "Task": "Convert the sold scope from Step 2 into a 1-page Crew Handoff Sheet: materials staging check, site protection rules, critical quality checkpoints, and client walkthrough items.",
                        "Inputs": "Approved Scope:\n[APPROVED_SCOPE]\nService Area: [CITY_OR_SERVICE_AREA]",
                        "Constraints": "- Use scannable checkboxes (`- [ ]`).\n- Active voice, short imperative sentences, no em dashes or en dashes.",
                        "Output": "Return a printable Markdown Crew Handoff & Jobsite QC Checklist.",
                    },
                    "handoff_note": "Pass the completed job summary into [COMPLETED_JOB_SUMMARY] in Step 4.",
                },
                {
                    "title": "TCF Step 4: Client Closeout, Review Capture & Referral Sequence",
                    "summary": "Generates the post-job signoff message, 5-star review request, and neighbor referral script.",
                    "sections": {
                        "Role": "Act as a Customer Experience & Retention Director for The Contractors Friend.",
                        "Context": "The highest-converting moment for reviews and referrals is immediately after the final jobsite walkthrough.",
                        "Task": "Write a 3-touch closeout sequence for [COMPANY_NAME]: (1) Same-day SMS thank-you and review link, (2) 3-day quality check-in email, and (3) Neighbor referral incentive card.",
                        "Inputs": "Company: [COMPANY_NAME]\nCity: [CITY_OR_SERVICE_AREA]\nCompleted Job Summary:\n[COMPLETED_JOB_SUMMARY]",
                        "Constraints": "- Warm, respectful, blue-collar professional tone.\n- No em dashes or en dashes.",
                        "Output": "Return the 3 labeled templates ready for CRM or SMS automation.",
                    },
                    "handoff_note": "Final step: load the 3 closeout templates into your field service dispatch tool.",
                },
            ],
        },
    ]

    for chain_spec in seed_chains_spec:
        existing_chain = db.query(Chain).filter(Chain.name == chain_spec["name"]).first()
        if existing_chain:
            continue
        chain = Chain(
            owner_id=owner_id,
            name=chain_spec["name"],
            description=chain_spec["description"],
            category_id=chains_cat.id,
        )
        db.add(chain)
        db.flush()

        for step_idx, st in enumerate(chain_spec["steps"], start=1):
            secs = st["sections"]
            body_text = "\n\n".join(f"## {k}\n{v}" for k, v in secs.items())
            p = Prompt(
                owner_id=owner_id,
                title=st["title"],
                body=body_text,
                sections=secs,
                summary=st["summary"],
                category_id=chains_cat.id,
                status="active",
                source="Lego Brick Seed System",
                works_best_on="any",
                rating=5,
                is_pinned=(step_idx == 1),
                embedding=deterministic_text_embedding(body_text),
                embedding_dim=64,
                embedding_model="local-ngram-64",
            )
            db.add(p)
            db.flush()

            db.add(
                PromptVersion(
                    owner_id=owner_id,
                    prompt_id=p.id,
                    version_number=1,
                    body=body_text,
                    sections=secs,
                    change_note="Initial Lego Brick seed version",
                    created_by="system",
                )
            )

            for v_spec in extract_variables(body_text, secs):
                db.add(
                    Variable(
                        owner_id=owner_id,
                        prompt_id=p.id,
                        name=v_spec["name"],
                        label=v_spec["label"],
                        default_value=v_spec["default_value"],
                        type=v_spec["type"],
                        required=v_spec["required"],
                        syntax_style=v_spec["syntax_style"],
                    )
                )

            db.add(
                ChainStep(
                    owner_id=owner_id,
                    chain_id=chain.id,
                    prompt_id=p.id,
                    step_number=step_idx,
                    handoff_note=st["handoff_note"],
                )
            )

    db.commit()
