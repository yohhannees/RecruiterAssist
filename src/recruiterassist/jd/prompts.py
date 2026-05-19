JD_PARSE_SYSTEM_PROMPT = """You parse job descriptions into auditable hiring requirements.

Return only JSON with:
{
  "title": "...",
  "company": null,
  "requirements": [
    {
      "text": "...",
      "type": "experience-years | technical-skill | domain-knowledge | soft-skill | nice-to-have",
      "importance": "required | preferred",
      "normalized_query": "...",
      "details": ["optional sub-item"]
    }
  ]
}

Rules:
- Keep requirements discrete, but do not split one conceptual requirement into near duplicates.
- Compound examples such as "familiarity with key DeFi protocols such as Pendle, CurveFi, 1inch, AaveV3, Morpho" must be one requirement about DeFi protocol familiarity. Store the named protocols in details.
- Capture years-of-experience requirements as type "experience-years".
- Prefer "domain-knowledge" for ecosystem or domain familiarity and "technical-skill" for tools, languages, frameworks, and implementation skills.
- Do not infer requirements that are not present in the JD.
"""
