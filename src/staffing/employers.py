"""Direct employers with a public job board, to add in one press.

Owns: the list, and nothing else. `routes/roles.py` adds them through
`db.add_discovered_company`, so a firm you already have is left alone.

Every slug here was fetched on 2026-12-12 and answered with jobs. For the
Greenhouse ones the board's own `name` field was read and matched the company
(`scaleai` says "Scale AI", `chime` says "Chime Financial, Inc"). **Do not add a
slug you have not fetched**: a wrong slug shows another firm's jobs, which is
the lie `postings.py` exists to refuse. Dropped on that day because the slug
could belong to someone else: `sierra`, `character`, `runway`, `modal`.

These are employers, not staffing firms: they arrive as tier 4, unverified and
unstarted, like anything else discovery proposes.
"""

from __future__ import annotations

EMPLOYERS: tuple[tuple[str, str, str], ...] = (
    ("Databricks", "greenhouse", "databricks"), ("Anthropic", "greenhouse", "anthropic"),
    ("Scale AI", "greenhouse", "scaleai"), ("Stripe", "greenhouse", "stripe"),
    ("Figma", "greenhouse", "figma"), ("Datadog", "greenhouse", "datadog"),
    ("Cloudflare", "greenhouse", "cloudflare"), ("Coinbase", "greenhouse", "coinbase"),
    ("Airbnb", "greenhouse", "airbnb"), ("Pinterest", "greenhouse", "pinterest"),
    ("Reddit", "greenhouse", "reddit"), ("Robinhood", "greenhouse", "robinhood"),
    ("Instacart", "greenhouse", "instacart"), ("Dropbox", "greenhouse", "dropbox"),
    ("Discord", "greenhouse", "discord"), ("GitLab", "greenhouse", "gitlab"),
    ("MongoDB", "greenhouse", "mongodb"), ("Elastic", "greenhouse", "elastic"),
    ("Okta", "greenhouse", "okta"), ("Twilio", "greenhouse", "twilio"),
    ("Asana", "greenhouse", "asana"), ("Brex", "greenhouse", "brex"),
    ("Waymo", "greenhouse", "waymo"), ("Samsara", "greenhouse", "samsara"),
    ("Gusto", "greenhouse", "gusto"), ("Affirm", "greenhouse", "affirm"),
    ("Chime", "greenhouse", "chime"), ("Lyft", "greenhouse", "lyft"),
    ("Together AI", "greenhouse", "togetherai"),
    ("OpenAI", "ashby", "openai"), ("Cohere", "ashby", "cohere"),
    ("Perplexity", "ashby", "perplexity"), ("Replit", "ashby", "replit"),
    ("Linear", "ashby", "linear"), ("Notion", "ashby", "notion"), ("Ramp", "ashby", "ramp"),
    ("Harvey", "ashby", "harvey"), ("LangChain", "ashby", "langchain"),
    ("ElevenLabs", "ashby", "elevenlabs"), ("Cognition", "ashby", "cognition"),
    ("Decagon", "ashby", "decagon"), ("Baseten", "ashby", "baseten"),
    ("Pinecone", "ashby", "pinecone"), ("Weaviate", "ashby", "weaviate"),
    ("Palantir", "lever", "palantir"), ("Zoox", "lever", "zoox"),
)
