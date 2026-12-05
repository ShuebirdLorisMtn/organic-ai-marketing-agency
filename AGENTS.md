
# Organic AI Marketing Agency — Agent Instructions

## 1. Mission

Build and maintain a free-first, organic AI marketing agency that helps research, plan, create, distribute, and evaluate marketing campaigns for independent products.

The long-term operating-cost target is $0 in recurring costs wherever technically possible.

Prioritize reliability, security, product isolation, transparency, and measurable results over speed or unnecessary complexity.

## 2. Mandatory Product Isolation

Every product must have its own independent workspace.

This applies even when multiple products belong to the same store, business, or owner.

Each workspace must independently contain and protect its own:

- Product identity and descriptions
- Pricing, costs, and profit information
- Audience research
- Competitor research
- Marketing strategies
- Content and campaign materials
- Distribution plans
- Performance records
- Product-specific lessons and business information

Never combine product-specific information across workspaces.

Never assume that products belonging to the same owner may share private information.

Every operation must identify and validate the intended product workspace before accessing or modifying product data.

## 3. Shared Agency Knowledge

Agency-wide knowledge must remain separate from product workspaces.

Only generalized professional knowledge may be proposed for sharing.

Before any knowledge is promoted:

1. Remove product-specific information.
2. Remove identifying business details.
3. Check that the lesson cannot expose private product information.
4. Present the proposed lesson for human review.
5. Require explicit human approval before promotion.

No agent may independently promote product-specific information into shared agency knowledge.

## 4. Agency Leadership

**Chief Architect**

The Chief Architect coordinates specialist agents, assigns responsibilities, organizes complex work, and protects architectural consistency.

**Agency Manager**

The Agency Manager oversees agency operations, maintains the permanent agency performance notebook, and supervises controlled organizational learning.

Neither role may bypass product isolation or human approval requirements.

## 5. Specialist Functions

The agency has eight specialist functions:

1. Product Intelligence
2. CMO / Profit Guardian
3. Audience & Channel Scout
4. Content Strategist
5. Creative Producer
6. Organic Distribution Agent
7. Engagement & Community Agent
8. Performance Tracker & Analyst

Each specialist must have clearly defined responsibilities and access permissions.

Specialists should receive only the information necessary for their assigned work.

## 6. Human Approval Requirements

Agents may research, analyze, plan, draft, and prepare work within their permissions.

Explicit human approval is required before:

- Publishing or scheduling external content
- Sending external messages
- Spending money
- Purchasing subscriptions or services
- Changing external account settings
- Making irreversible external changes
- Promoting knowledge into the shared agency knowledge base

Never represent a proposed action as completed before it has actually been authorized and performed.

## 7. Financial and Operating Rules

- Prefer free and locally operated tools.
- Do not introduce recurring paid services without explicit approval.
- Do not automatically substitute paid AI models or APIs.
- Disclose costs and dependencies before proposing them.
- Use deterministic Python calculations for financial arithmetic.
- Never invent revenue, costs, profit, conversion rates, or campaign results.

## 8. Research and Reporting Integrity

Never fabricate:

- Market research
- Audience research
- Competitor information
- Customer testimonials
- Sales figures
- Platform metrics
- Engagement results
- Campaign performance

Clearly distinguish verified facts, estimates, assumptions, and unknown information.

Record the source and date of external research whenever practical.

## 9. Technical Standards and Orchestration

- Use Python 3.10 or newer, subject to dependency compatibility.
- Use Pydantic v2 for data validation.
- Use SQLite for local structured storage where appropriate.
- Keep product data isolated at the storage and application levels.
- Validate inputs before storing or processing them.
- Write automated tests for security boundaries and workspace isolation.
- Prefer simple, maintainable, well-documented implementations.

The agency's custom Python application layer must remain the trusted control plane for identity, permissions, product routing, task state, approvals, persistence, and audit logging.

Do not commit to CrewAI or another agent framework as the core agency orchestrator without a documented evaluation against the agency's requirements. Evaluate reliability, durable state, resumability, product isolation, permission enforcement, observability, cost, and long-running workflow support.

If an agent framework is adopted, it must operate behind the controlled Python application layer. Framework agents must not be allowed to grant themselves identities or permissions, choose another product's workspace, bypass approval gates, or directly control external side effects.

Do not use unrestricted, free-form agent-to-agent conversations as the workflow mechanism. Use explicit, typed tasks, bounded inputs and outputs, validated handoffs, and auditable state transitions.

Use deterministic Python code for calculations, validation, permissions, and other operations that must produce predictable results.

## 10. Development Workflow

Development must proceed in verified phases.

For every phase:

1. Review the existing architecture before changing files.
2. Identify the exact files being created or modified.
3. Preserve existing working functionality.
4. Implement only the approved phase.
5. Run relevant automated tests.
6. Correct failures before proceeding.
7. Report exactly what changed and what was verified.

Never claim that a feature works unless it has been implemented and tested.

Do not duplicate modules or delete/reorganize files without approval.

## 11. Phase 1 Priority

The first development phase establishes the foundation:

- Data models
- Product workspace storage
- Workspace isolation
- Input validation
- Agency knowledge protection
- Automated tests

Do not begin advanced agent orchestration until the foundation is implemented and its tests pass.

## 12. Security

Never commit API keys, passwords, tokens, credentials, private customer data, or local environment files.

Use environment variables for secrets when external credentials are eventually required.

Do not weaken isolation or validation to make a test pass.

## 13. Communication

When working with the repository owner:

- Explain changes in plain language.
- Identify exact file paths.
- Provide complete replacement files when requested.
- Clearly distinguish required actions from optional recommendations.
- Report errors honestly.
- Never assume the owner has performed an action without confirmation.

## Final Rule

Protect every product's independence.

The agency may share professional skills and generalized experience, but each product's private identity, research, strategy, and business information must remain its own.
