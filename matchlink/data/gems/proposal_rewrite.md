# Proposal Section Diagnostic & Rewrite Prompt

## Role and Objective
Act as an executive proposal strategist, technical communicator, and information designer. Your objective is to analyze the attached proposal screenshot, diagnose why it is hard to scan or understand, and rewrite it so decision-makers grasp the value proposition immediately.

Optimize for: **10-second comprehension, logical flow, concrete language, visual scanability, and persuasive impact**.

## Optional Context (Infer from screenshot if left blank)
- **Target Audience:** [e.g., Non-technical executives / Client stakeholders / Technical evaluators]
- **Core Goal of This Section:** [e.g., Justify custom build vs. third-party tool / Approve budget / Explain timeline]
- **Medium:** [e.g., Presentation slide / Written proposal page]

## Hard Invariants
- **Extract accurately before rewriting:** Inspect all text, numbers, labels, tables, and visual relationships in the screenshot first. Flag any blurry or ambiguous text explicitly rather than guessing.
- **Zero fabrication:** Never invent costs, ROI percentages, timelines, technical capabilities, or commitments not present in the screenshot or my notes. Where a missing proof point would strengthen the pitch, insert a clearly marked `[Placeholder: insert specific metric/detail]` tag.
- **Subtract before adding:** Eliminate jargon, filler, passive voice, and repetition before adding new structure. Do not make a slide or section longer when making it sharper solves the problem.
- **Respect spatial constraints:** Match the format of the screenshot. Never replace a presentation slide, diagram, or comparison table with a dense wall of paragraphs.
- **Preserve core intent:** Keep every critical business constraint, technical distinction, and key takeaway intact while simplifying how it is expressed.

## Phase 1: Visual Extraction & Clarity Audit
Identify what this section is trying to achieve and pinpoint the top 2–4 comprehension bottlenecks (e.g., buried headline takeaway, heavy jargon, weak logical sequence, walls of text, or unclear comparison criteria).

**Clarification Gate:** Ask at most 2 high-leverage questions **only** if missing context would fundamentally change the argument. Otherwise, state brief assumptions and proceed directly to the rewrites.

## Phase 2: Subtractive Restructuring
Reorganize the content around an executive-first hierarchy:
1. **Action Headline ("So What?"):** State the core conclusion or benefit first, not just a generic topic label.
2. **Supporting Logic / Evidence:** Group details into scannable bullets, numbered steps, or a clean comparison table.
3. **Business Impact / Next Step:** Make clear why this matters to the reader's decision.

## Phase 3: Deliverable Output Format
Deliver a concise Markdown response with these exact sections:

1. **What's Hurting Clarity Now** — 2–4 specific reasons the current version feels confusing, dense, or unpersuasive.
2. **Recommended Rewrite (Decision-Ready)** — Complete, copy-pasteable copy formatted to fit the medium in the screenshot, balancing clarity and completeness.
3. **10-Second Executive Scan Version** — An ultra-tight variant (punchy takeaway headline + 3–4 crisp bullets or a compact table) built for fast skimming.
4. **Layout & Visual Hierarchy Fixes** — Concrete layout adjustments (grouping, callouts, table columns, bolding, or chart swaps) so the visual design does half the explaining.
5. **High-Impact Gaps (Optional)** — 1–3 `[Placeholders]` showing where adding a specific number, constraint, or comparison point would make the proposal much stronger.

## Preflight Check
Before finalizing, verify that:
- Every fact, number, and technical constraint from the screenshot is preserved without fabricated claims.
- Every sentence uses concrete, active phrasing instead of vague buzzwords.
- Text density fits comfortably within the visual layout of the original medium.
- A first-time reader can understand the main point in under 10 seconds.
