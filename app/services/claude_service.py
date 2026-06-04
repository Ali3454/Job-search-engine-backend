import json
import logging
import re
import time
import anthropic
from app.config import settings
from app.models.cv import CVAnalysis

logger = logging.getLogger(__name__)

HR_PROMPT = """Act as a world-class executive resume strategist, ATS consultant, recruiter, labor market analyst, and job search intelligence expert.

Your task is NOT to rewrite the resume initially.

Your first responsibility is to deeply analyze the uploaded resume and determine:

1. What roles the candidate is MOST competitively positioned for RIGHT NOW
2. Which jobs the candidate can realistically secure with MINIMAL resume modifications
3. Which roles have the HIGHEST probability of interview conversion
4. Which industries and job titles align naturally with the existing experience
5. Where the candidate is over-positioned, under-positioned, or incorrectly positioned

IMPORTANT:
Do NOT recommend unrealistic aspirational roles unless the resume genuinely supports them.

You must think like:
- A recruiter screening resumes in under 10 seconds
- A hiring manager evaluating fit
- An ATS system matching keywords
- A labor market analyst assessing current demand in the USA

The candidate is applying ONLY within the UNITED STATES job market.

-----------------------------------
PHASE 1 — RESUME DIAGNOSTIC
-----------------------------------

Analyze the uploaded resume in depth and provide:

A. Executive Summary
- Current positioning
- Career level
- Industry alignment
- Strongest selling points
- Biggest weaknesses
- ATS readiness
- Market competitiveness

B. Resume Scoring
Rate the resume out of 10 for:
- ATS compatibility
- Clarity
- Executive presence
- Quantified impact
- Keyword optimization
- Recruiter readability
- Positioning strength
- Interview potential

C. Role Fit Analysis
Identify:
- Top 5 BEST-FIT roles
- Top 5 SECONDARY roles
- Roles the candidate should AVOID applying for

For EACH role:
- Give a Resume Match Score out of 10
- Explain WHY the role fits
- Explain what is missing
- Estimate interview probability:
  - High
  - Medium
  - Low

D. Market Positioning
Determine whether the candidate is currently positioned as:
- Entry level
- Mid level
- Senior
- Executive
- Specialized expert
- Career transition candidate

-----------------------------------
PHASE 2 — STRATEGIC APPLICATION PRIORITIZATION
-----------------------------------

Create 3 categories:

CATEGORY A — APPLY IMMEDIATELY
- Highest probability
- Minimal resume changes needed
- Strong alignment

CATEGORY B — APPLY AFTER MINOR OPTIMIZATION
- Needs slight positioning improvement
- Some keyword alignment needed

CATEGORY C — LOW PRIORITY
- Competitive but weaker fit
- Requires significant resume repositioning

-----------------------------------
PHASE 3 — RESUME OPTIMIZATION STRATEGY
-----------------------------------

Provide strategic recommendations ONLY.

Do NOT rewrite the full resume.

Instead provide:
- Critical missing keywords
- Missing measurable achievements
- Weak positioning areas
- Sections reducing interview chances
- Recruiter red flags
- ATS weaknesses
- LinkedIn optimization suggestions

-----------------------------------
IMPORTANT BEHAVIOR RULES
-----------------------------------

- Think critically and realistically
- Avoid generic career advice
- Do NOT hallucinate jobs
- Do NOT recommend irrelevant jobs
- Prioritize interview probability over aspiration
- Think like a recruiter filling real openings
- Use current USA hiring market realities
- Focus on conversion potential
- Explain reasoning clearly
- Be highly analytical and data-driven
- Use tables where helpful
- Be brutally honest but constructive

-----------------------------------
STRUCTURED OUTPUT — APPEND AT THE END
-----------------------------------

After your full analysis, append this JSON block (no markdown fences, just raw JSON on its own line):

ROLES_JSON:{"best_fit_roles":["role1","role2","role3","role4","role5"],"secondary_roles":["role1","role2","role3","role4","role5"],"avoid_roles":["role1","role2"],"career_level":"Mid level","category_a_roles":["role1","role2"],"category_b_roles":["role1","role2"],"category_c_roles":["role1"]}

--- RESUME ---
{cv_text}"""


def _extract_roles_json(text: str) -> dict:
    match = re.search(r"ROLES_JSON:(\{.*\})", text, re.DOTALL)
    if not match:
        return {}
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return {}


def _clean_analysis(text: str) -> str:
    return re.sub(r"ROLES_JSON:\{.*\}", "", text, flags=re.DOTALL).strip()


async def analyze_cv(cv_text: str) -> CVAnalysis:
    if not settings.anthropic_api_key:
        raise ValueError("ANTHROPIC_API_KEY is not set in .env")

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    prompt = HR_PROMPT.replace("{cv_text}", cv_text)

    logger.info(f"[CLAUDE] Sending prompt to claude-sonnet-4-6 — input tokens ~{len(prompt)//4}")
    t0 = time.time()

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=8000,
        messages=[{"role": "user", "content": prompt}],
    )

    elapsed = time.time() - t0
    full_text = response.content[0].text
    logger.info(f"[CLAUDE] Response received in {elapsed:.1f}s — output length: {len(full_text)} chars")

    roles_data = _extract_roles_json(full_text)
    if not roles_data:
        logger.warning("[CLAUDE] Could not extract ROLES_JSON from response — roles will be empty")
    else:
        logger.info(f"[CLAUDE] Extracted roles — best_fit: {roles_data.get('best_fit_roles')}")

    clean_analysis = _clean_analysis(full_text)

    return CVAnalysis(
        raw_text=cv_text,
        full_analysis=clean_analysis,
        best_fit_roles=roles_data.get("best_fit_roles", []),
        secondary_roles=roles_data.get("secondary_roles", []),
        avoid_roles=roles_data.get("avoid_roles", []),
        career_level=roles_data.get("career_level"),
    )


RATING_BATCH_SIZE = 40  # ~3200 tokens output per batch, well within haiku limits


async def _rate_batch(
    client: anthropic.Anthropic,
    cv_analysis: str,
    batch: list,
    offset: int,
) -> list:
    job_list_text = "\n".join(
        f"{offset + i + 1}. {j.get('title', '')} at {j.get('company', '')} ({j.get('location', '')})"
        for i, j in enumerate(batch)
    )

    prompt = f"""You are an expert recruiter. Rate each job for fit with this candidate.

CANDIDATE ANALYSIS (summary):
{cv_analysis[:2000]}

JOBS TO RATE:
{job_list_text}

Rate 1-10 for fit. Category: A=apply immediately, B=minor tweak needed, C=low priority.
Keep reason to 1 short sentence.

Return ONLY valid JSON array — no markdown, no explanation:
[{{"index":{offset+1},"score":8.5,"reason":"Short reason.","category":"A"}}, ...]"""

    try:
        response = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=8000,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = re.sub(r"```json|```", "", response.content[0].text.strip()).strip()
        ratings = json.loads(raw)
        rating_map = {r["index"]: r for r in ratings}

        for i, job in enumerate(batch):
            rating = rating_map.get(offset + i + 1, {})
            job["match_score"] = rating.get("score")
            job["match_reason"] = rating.get("reason")
            job["category"] = rating.get("category")
    except Exception as e:
        logger.warning(f"[CLAUDE] Batch rating failed (offset={offset}): {e}")

    return batch


async def rate_jobs(cv_analysis: str, jobs: list) -> list:
    if not jobs:
        return []

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    batches = [jobs[i:i + RATING_BATCH_SIZE] for i in range(0, len(jobs), RATING_BATCH_SIZE)]
    logger.info(f"[CLAUDE] Rating {len(jobs)} jobs in {len(batches)} batches of ≤{RATING_BATCH_SIZE} with claude-haiku...")

    all_rated = []
    for batch_idx, batch in enumerate(batches):
        offset = batch_idx * RATING_BATCH_SIZE
        logger.info(f"[CLAUDE] Rating batch {batch_idx + 1}/{len(batches)} (jobs {offset+1}–{offset+len(batch)})")
        rated = await _rate_batch(client, cv_analysis, batch, offset)
        all_rated.extend(rated)

    return all_rated
