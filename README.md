Organic AI Marketing Agency

Overview

The Organic AI Marketing Agency is a modular, multi-agent marketing system designed to research, plan, create, distribute, and evaluate organic marketing campaigns for independent products.

The agency is built around one essential principle:

Every product is its own independent business workspace.

Products must never become mixed together, even when they belong to the same store or owner.

The system is designed to operate with a target recurring cost of $0 wherever technically possible.

Core Mission

Build an intelligent marketing agency that becomes more capable through experience while protecting each product's identity, information, and business interests.

The agency should:

- Research products and their markets.
- Identify audiences and organic marketing opportunities.
- Develop marketing strategies.
- Create content and campaign materials.
- Support organic distribution and community engagement.
- Measure performance and learn from results.
- Improve its professional capabilities over time.

Agency Architecture

Executive Oversight

Chief Architect

- Coordinates specialist agents.
- Organizes complex assignments.
- Maintains workflow consistency.
- Ensures specialists work within their defined responsibilities.

Agency Manager

- Oversees agency operations.
- Maintains the permanent agency performance notebook.
- Tracks organizational learning and improvement.
- Supervises controlled knowledge promotion.

Specialist Teams

The agency includes eight independent specialist functions:

1. Product Intelligence
2. CMO / Profit Guardian
3. Audience & Channel Scout
4. Content Strategist
5. Creative Producer
6. Organic Distribution Agent
7. Engagement & Community Agent
8. Performance Tracker & Analyst

Each specialist has defined responsibilities and access boundaries.

Independent Product Workspaces

Every product receives its own workspace.

Example:

workspaces/
├── product-alpha/
├── product-beta/
└── product-gamma/

Products belonging to the same store must still remain independent.

Product-specific information must remain inside its original workspace, including:

- Product identity and descriptions
- Pricing and costs
- Audience research
- Competitor research
- Marketing strategies
- Campaign materials
- Performance records
- Customer and business information

No agent may use another product's private information without explicit authorization.

Shared Agency Knowledge

The agency may improve through experience.

However, sharing knowledge between product workspaces is controlled.

General professional lessons may be proposed for agency-wide knowledge after they have been separated from product-specific information and reviewed by a human.

Examples of potentially shareable knowledge:

- General content-writing techniques
- Broad marketing principles
- Reusable workflow improvements
- Generalized lessons about campaign execution

Product identities, private research, pricing, audiences, campaign records, and other identifying information must not be promoted into shared knowledge.

Human review is required before promotion.

Financial and Operating Principles

The agency follows a free-first operating model.

- Target recurring operating cost: $0.
- Prefer local and free tools.
- No automatic paid model substitutions.
- No paid subscriptions or services without human approval.
- No advertising purchases without human approval.
- Financial calculations must use deterministic code rather than language-model estimates.

Human Approval and Safety

Agents may research, analyze, plan, and prepare work independently within their permissions.

They must not independently:

- Publish content.
- Send external messages.
- Spend money.
- Purchase subscriptions.
- Change account settings.
- Make irreversible external changes.

These actions require explicit human approval.

The agency must never invent research, sales figures, customer testimonials, platform metrics, or campaign results.

Development Roadmap

Phase 1 — Foundation

- Data models
- Product workspace storage
- Workspace isolation
- Input validation
- Agency knowledge protection
- Automated tests

Phase 2 — Agency Infrastructure

- Agency operating framework
- Chief Architect coordination
- Agency Manager oversight
- Specialist definitions
- Workflow orchestration

Phase 3 — Product Intelligence

- Product intake
- Product research
- Market and audience analysis
- Product-specific knowledge management

Phase 4 — Marketing Operations

- Strategy development
- Content creation
- Organic distribution planning
- Community engagement
- Performance analysis

Phase 5 — Controlled Learning

- Performance notebook
- Generalized professional learning
- Human-reviewed knowledge promotion
- Continuous workflow improvement

Development Standards

- Python 3.10 or newer, subject to dependency compatibility.
- Pydantic v2 for data validation.
- SQLite for local structured storage where appropriate.
- Automated tests for isolation and security boundaries.
- Clear separation between product data and agency-wide knowledge.
- No unnecessary paid infrastructure.

Project Status

The current repository is a Python package, not a web application. It already
provides isolated product workspaces and storage, access controls and audit
records, source-tracked research findings, persistent campaign and content
records, product-scoped task and approval queues, and append-only performance
history. Campaign content can be listed by product and queried in a calendar
range; only approved, scheduled, or published items with a relevant event time
appear, and published items use their recorded publication time.

External trend discovery, AI-provider integrations, media generation,
platform publishing and analytics connectors, and a user interface are not
implemented. Stored status and schedule fields do not by themselves publish
content or verify results from an external service. Roadmap items remain
objectives until implemented and tested.

Development proceeds in verified phases. Each phase must be tested before the next begins.

---

The goal is not simply to create marketing agents.

The goal is to build an independent, continuously improving organic marketing agency that protects every product it serves.
