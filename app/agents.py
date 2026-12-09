from dataclasses import dataclass
from typing import Any, Dict, List, Tuple
from app.finance import FinancialInputs, calculate_unit_and_campaign_economics
from app.integrations import run_web_research
from app.llm import generate_structured


@dataclass(frozen=True)
class AgentProfile:
    agent_id: str
    name: str
    title: str
    responsibilities: List[str]
    allowed_actions: List[str]
    forbidden_actions: List[str]


AGENTS: Dict[str, AgentProfile] = {
    "chief_strategist": AgentProfile(
        agent_id="chief_strategist",
        name="Agent 1 — Chief Marketing Strategist",
        title="Strategy & Coordination",
        responsibilities=["Understand business goals", "Develop organic strategies", "Define campaign priorities"],
        allowed_actions=["develop_strategy", "weekly_report"],
        forbidden_actions=["publish_external", "spend_budget", "grant_permissions"],
    ),
    "market_researcher": AgentProfile(
        agent_id="market_researcher",
        name="Agent 2 — Market Researcher",
        title="Audience & Competitor Intelligence",
        responsibilities=["Analyze target audiences", "Research competitors", "Identify search intent & trends"],
        allowed_actions=["conduct_research", "daily_research"],
        forbidden_actions=["publish_external", "spend_budget", "modify_financials"],
    ),
    "content_creator": AgentProfile(
        agent_id="content_creator",
        name="Agent 3 — Content Creator",
        title="Multi-Platform Organic Content",
        responsibilities=["Write posts & scripts", "Generate captions & hashtags", "Preserve brand voice"],
        allowed_actions=["create_content"],
        forbidden_actions=["publish_external", "spend_budget", "approve_requests"],
    ),
    "distribution_specialist": AgentProfile(
        agent_id="distribution_specialist",
        name="Agent 4 — Organic Distribution Specialist",
        title="Schedules & Channel Optimization",
        responsibilities=["Build posting schedules", "Select organic channels & communities", "Propose publish actions"],
        allowed_actions=["plan_distribution", "calendar_prep"],
        forbidden_actions=["publish_without_approval", "spend_budget"],
    ),
    "community_manager": AgentProfile(
        agent_id="community_manager",
        name="Agent 5 — Community & Engagement Manager",
        title="Audience Engagement & Feedback",
        responsibilities=["Draft comment replies", "Design community loops", "Monitor feedback"],
        allowed_actions=["plan_engagement"],
        forbidden_actions=["send_external_without_approval", "spend_budget"],
    ),
    "analytics_specialist": AgentProfile(
        agent_id="analytics_specialist",
        name="Agent 6 — Analytics & Optimization Specialist",
        title="Performance & Learning",
        responsibilities=["Evaluate campaign KPIs", "Identify winners/losers", "Recommend optimizations"],
        allowed_actions=["evaluate_analytics", "performance_review", "recurring_optimization"],
        forbidden_actions=["publish_external", "spend_budget"],
    ),
    "financial_analyst": AgentProfile(
        agent_id="financial_analyst",
        name="Agent 7 — Financial & Profitability Analyst",
        title="Deterministic Margin & ROI Modeling",
        responsibilities=["Calculate margins & break-even", "Evaluate campaign economics", "Flag inefficient offers"],
        allowed_actions=["analyze_financials"],
        forbidden_actions=["publish_external", "spend_budget", "ai_arithmetic"],
    ),
}


def get_agent_profile(agent_id: str) -> AgentProfile:
    if agent_id not in AGENTS:
        raise ValueError(f"Unknown agent_id: {agent_id}")
    return AGENTS[agent_id]


def check_agent_permission(agent_id: str, action: str) -> None:
    profile = get_agent_profile(agent_id)
    if action not in profile.allowed_actions:
        raise PermissionError(f"Agent '{agent_id}' is not permitted to execute action '{action}'.")


def run_agent_task(agent_id: str, action: str, context: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    check_agent_permission(agent_id, action)
    biz = context.get("business", {})
    biz_name = biz.get("name", "Business")
    voice = biz.get("brand_voice", "Authentic")
    audience = biz.get("target_audience", "Core customers")
    channels = [c.strip() for c in biz.get("channels", "YouTube,Instagram").split(",") if c.strip()]
    objective = context.get("objective", "Grow organic awareness and qualified leads")
    memories = context.get("memories", [])
    memory_snippet = "; ".join([f"{m['category']}: {m['title']}" for m in memories[:5]]) or "No prior history yet."

    if agent_id == "chief_strategist":
        fallback = {
            "strategy_summary": f"Organic pillar strategy for {biz_name}: educate {audience} around '{objective}' using proof-driven storytelling in a {voice} tone.",
            "pillars": ["Problem-aware educational hooks", "Behind-the-scenes authenticity", "Customer proof & Q&A"],
            "priorities": [f"Focus primary cadence on {', '.join(channels[:2]) or 'YouTube'}", "Repurpose long-form core assets into short clips", "Capture audience questions for next week"],
            "kpi_targets": "Reach +20%, engagement rate >= 4.0%, measurable click/lead tracking per CTA.",
        }
        return generate_structured(
            "You are Chief Marketing Strategist for an organic-only agency ($0 ad spend).",
            f"Business: {biz_name}\nIndustry: {biz.get('industry')}\nVoice: {voice}\nAudience: {audience}\nChannels: {channels}\nObjective: {objective}\nPast Memory: {memory_snippet}\nReturn JSON keys: strategy_summary, pillars (list), priorities (list), kpi_targets.",
            fallback,
        )

    if agent_id == "market_researcher":
        live_search = run_web_research(f"{biz_name} {biz.get('industry', '')} {objective}")
        fallback = {
            "audience_insights": f"{audience} respond strongest to clear tutorials, transparent pricing/value, and relatable real-world use cases.",
            "search_intent_themes": [f"How to choose {biz.get('industry', 'products')}", f"Best tips for {audience}", f"{biz_name} honest review & behind the scenes"],
            "competitor_gaps": f"Competitors ({biz.get('competitors') or 'category leaders'}) focus on promotional posts rather than helpful community answers.",
            "opportunities": ["Publish FAQ short-form series", "Answer niche community threads weekly"],
            "live_search_data": live_search,
        }
        output, provider = generate_structured(
            "You are Market Researcher for an organic marketing agency.",
            f"Business: {biz_name}\nAudience: {audience}\nCompetitors: {biz.get('competitors')}\nObjective: {objective}\nLive Web Context: {live_search}\nPast Memory: {memory_snippet}\nReturn JSON keys: audience_insights, search_intent_themes (list), competitor_gaps, opportunities (list).",
            fallback,
        )
        output["live_search_data"] = live_search
        return output, provider

    if agent_id == "content_creator":
        primary = channels[0] if channels else "Instagram"
        secondary = channels[1] if len(channels) > 1 else "YouTube"
        fallback = {
            "items": [
                {
                    "platform": primary,
                    "content_type": "short_video_script",
                    "title": f"{biz_name}: Why {objective[:40]} Matters",
                    "body": f"[HOOK 0-3s] Most people miss this about {biz.get('industry', 'our craft')}.\n[VALUE] Here is how {biz_name} solves it naturally in a {voice} way.\n[CTA] Comment your biggest question below for part 2!",
                    "hashtags": f"#{biz_name.replace(' ', '')} #OrganicGrowth #Tips",
                },
                {
                    "platform": secondary,
                    "content_type": "carousel_or_post",
                    "title": f"3 Mistakes {audience[:35]} Avoid",
                    "body": f"1) Guessing without data\n2) Ignoring community feedback\n3) Skipping consistent value.\nSave this post and explore {biz_name}!",
                    "hashtags": "#CommunityFirst #ValueDriven",
                },
            ]
        }
        return generate_structured(
            f"You are Content Creator. Maintain strict brand voice: {voice}.",
            f"Business: {biz_name}\nObjective: {objective}\nPlatforms: {channels[:3]}\nResearch: {context.get('research', {})}\nReturn JSON key: items (list of objects with platform, content_type, title, body, hashtags).",
            fallback,
        )

    if agent_id == "distribution_specialist":
        fallback = {
            "schedule": [
                {"platform": ch, "recommended_time": f"Day {idx + 1} 10:00 AM Local", "community_target": f"Organic {ch} niche followers & relevant hashtags"}
                for idx, ch in enumerate(channels[:3] or ["Instagram", "YouTube"])
            ],
            "distribution_notes": "Stagger native uploads across channels; avoid cross-posting identical watermarks.",
        }
        return generate_structured(
            "You are Organic Distribution Specialist ($0 paid spend).",
            f"Business: {biz_name}\nChannels: {channels}\nContent Count: {len(context.get('content_items', []))}\nReturn JSON keys: schedule (list of platform, recommended_time, community_target), distribution_notes.",
            fallback,
        )

    if agent_id == "community_manager":
        fallback = {
            "engagement_strategy": f"Reply to every comment within 4 hours using {voice} tone; ask a follow-up question to spark thread depth.",
            "reply_templates": [
                {"scenario": "Positive feedback", "draft_reply": f"Thank you so much! Really glad this resonated—what topic should {biz_name} cover next?"},
                {"scenario": "Product/price question", "draft_reply": "Great question! Let us break down the exact details for you right here so everything is transparent."},
            ],
            "community_opportunities": ["Pin top FAQ comment on every video", "Run weekly audience poll"],
        }
        return generate_structured(
            "You are Community and Engagement Manager.",
            f"Business: {biz_name}\nVoice: {voice}\nObjective: {objective}\nReturn JSON keys: engagement_strategy, reply_templates (list of scenario, draft_reply), community_opportunities (list).",
            fallback,
        )

    if agent_id == "analytics_specialist":
        hist = context.get("analytics_history", [])
        total_imp = sum(h.get("impressions", 0) for h in hist)
        total_eng = sum(h.get("engagements", 0) for h in hist)
        eng_rate = round((total_eng / total_imp) * 100, 2) if total_imp > 0 else 0.0
        fallback = {
            "historical_summary": f"Observed {len(hist)} records: {total_imp} impressions, {total_eng} engagements ({eng_rate}% engagement rate).",
            "winning_patterns": ["Educational hooks and direct question CTAs drive higher saves/comments."],
            "recommended_optimizations": ["Double down on top-engaging platform", "Retire low-retention intros", "Log conversions per link UTM."],
            "next_kpis": {"target_engagement_rate_pct": max(4.0, round(eng_rate + 1.0, 2)), "tracking_cadence": "weekly"},
        }
        return generate_structured(
            "You are Analytics and Optimization Specialist.",
            f"Business: {biz_name}\nObjective: {objective}\nHistorical Stats: total_impressions={total_imp}, total_engagements={total_eng}, avg_eng_rate={eng_rate}%\nMemory: {memory_snippet}\nReturn JSON keys: historical_summary, winning_patterns (list), recommended_optimizations (list), next_kpis (object).",
            fallback,
        )

    if agent_id == "financial_analyst":
        prod = context.get("product") or {}
        fin_inp = FinancialInputs(
            selling_price=float(prod.get("selling_price", context.get("selling_price", 49.0))),
            unit_cost=float(prod.get("unit_cost", context.get("unit_cost", 15.0))),
            variable_marketing_cost=float(prod.get("variable_marketing_cost", context.get("variable_marketing_cost", 0.0))),
            fixed_campaign_cost=float(context.get("fixed_campaign_cost", 0.0)),
            expected_units=int(context.get("expected_units", 25)),
            actual_units_sold=int(context.get("actual_units_sold", 0)),
        )
        deterministic_metrics = calculate_unit_and_campaign_economics(fin_inp)
        summary = (
            f"Deterministic Analysis: Gross margin {deterministic_metrics['gross_margin_pct']}% "
            f"(${deterministic_metrics['gross_profit_per_unit']}/unit), "
            f"Contribution margin ${deterministic_metrics['contribution_margin_per_unit']}/unit, "
            f"Break-even units: {deterministic_metrics['break_even_units']}, "
            f"Status: {deterministic_metrics['viability_status']}."
        )
        return {"metrics": deterministic_metrics, "summary": summary}, "deterministic_python"

    raise ValueError(f"Unhandled agent: {agent_id}")
