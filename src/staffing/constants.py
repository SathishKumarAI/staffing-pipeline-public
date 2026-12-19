"""Every value the rest of the system agrees on: tiers, statuses, cadence, paths.

One edit here changes the system. Nothing below this file invents its own
status string or follow-up interval.
"""

from __future__ import annotations

from pathlib import Path

APP_DIR = Path.home() / ".staffing-pipeline"
DB_PATH = APP_DIR / "pipeline.db"
# The UI's files. Run from the source tree: the Docker image keeps web/ beside src/.
WEB_DIR = Path(__file__).resolve().parents[2] / "web"
# The 200-firm starter workbook that ships with the app (data/). An empty
# database loads it on first start, so a new user does not begin with nothing.
STARTER_WORKBOOK = WEB_DIR.parent / "data" / "US_Staffing_JobSearch_Workbook.xlsx"
# The imported recruiter CRM, built by scripts/crm_ingest.py out of the pasted
# exports. A SEPARATE file, and opened read-only: it holds ~7,500 people of
# which most are a bare email address, and letting that into pipeline.db would
# bury the 200 firms you actually work. Absent is a normal state — the screen
# says how to build it rather than erroring.
CRM_DB_PATH = APP_DIR / "crm-import.db"
# Copies kept in <db parent>/backups before a migration or an import rewrites
# the file. Ten is weeks of history for a database measured in kilobytes.
BACKUPS_KEPT = 10

# --- tiers (guide section 3) -------------------------------------------------
TIER_SPECIALIST = 1     # firms whose category matches your field — apply first
TIER_MEGA = 2           # register once, set alerts, do not chase
TIER_REGIONAL = 3       # boutique/regional — the relationship plays
TIER_CONSULTING = 4     # direct employers, not recruiters

TIER_LABEL = {
    TIER_SPECIALIST: "Specialist in my field",
    TIER_MEGA: "Mega-generalist",
    TIER_REGIONAL: "Regional / boutique",
    TIER_CONSULTING: "Consulting (direct employer)",
}

# Weekly effort split from the guide: 70% tier 1+3, 20% tier 2, 10% tier 4.
TIER_MIX = {TIER_SPECIALIST: 0.45, TIER_REGIONAL: 0.25, TIER_MEGA: 0.20, TIER_CONSULTING: 0.10}
WEEKLY_TARGET = 7       # 5-8 new companies a week is the sustainable pace

# --- statuses (guide section 5) ---------------------------------------------
STATUSES = [
    "Not Started", "Applied", "Recruiter Contacted", "Call Scheduled",
    "Submitted to Client", "Interview", "Offer", "Closed",
]
STATUS_OPEN = STATUSES[:-1]

# --- screens -----------------------------------------------------------------
# The screens (twenty-one on 2026-12-18), and therefore the URLs the server will answer with
# index.html so that /board can be reloaded, bookmarked and pasted to yourself.
#
# An explicit list, not a catch-all fallback. A fallback that answers index.html
# for anything unmatched turns a typo in a <script src> into a 200 of HTML that
# the browser then fails to parse as JavaScript — and `web/js` has no build step
# to catch a renamed file, so 404 is the only thing that tells you. Adding a
# screen means this list, `DRAW` in web/js/main.js, and a
# `<section id="view-…">` in index.html; a test pins the three together.
VIEWS = ["today", "board", "queue", "journal", "review", "companies", "contacts", "network",
         "roles", "jobs", "insights", "strategy", "me", "practice", "status", "docs",
         "playbook", "settings", "activity", "crm", "paste"]

# --- jobs you are going for --------------------------------------------------
# In order: a job only moves forward by itself (a round moves it to
# interviewing). A value not on these lists is a 400.
JOB_STAGES = ("saved", "applied", "interviewing", "offer", "closed")
ROUND_KINDS = {
    "recruiter": "Recruiter screen",
    "phone": "Phone screen",
    "technical": "Technical interview",
    "take_home": "Take-home exercise",
    "panel": "Panel or onsite",
    "manager": "Hiring manager",
    "final": "Final round",
}

# --- dropping a recruiter ----------------------------------------------------
# Why you stopped working with someone. A fixed vocabulary rather than free
# text, for the same reason `FILTERS` and `STATUSES` are fixed: "moved to
# Canada", "relocated" and "left the US" are one reason written three ways, and
# three ways cannot be counted, filtered or reasoned about later. A note beside
# it carries whatever the vocabulary cannot.
#
# A reason NOT on this list is a 400, never a default — the lesson the unknown
# filter taught, which answered 200 with all 505 rows and looked right.
# What a contact is to you. A value not on this list is a 400.
CONTACT_KINDS = {
    "recruiter": "Recruiter",
    "hiring_manager": "Hiring manager",
    "referral": "Can refer me",
    "peer": "Peer in my field",
}

DROP_REASONS = {
    "unhelpful":    "Not helpful",
    "moved":        "Moved — different country or market",
    "left_firm":    "No longer at that firm",
    "no_reply":     "Never replied",
    "not_my_field": "Places for a field I do not work",
    "duplicate":    "Duplicate of someone already filed",
    "other":        "Other — see the note",
}

# --- tasks -------------------------------------------------------------------
# kind -> (label, days after the task before it is due)
TASK_KINDS = {
    "research": ("Verify the firm is real and find a named recruiter", 0),
    "apply": ("Apply on the company website (get into their ATS)", 1),
    "outreach": ("Send the recruiter a short, specific note", 1),
    "follow_up": ("Follow up once — then let it simmer", 6),
    # What comes after a reply. None is queued by the app: you add one, with
    # its day, from the firm's record, because only you know the day.
    "call": ("Call with the recruiter", 0),
    "check_in": ("Ask the recruiter about your submission", 3),
    "interview": ("Interview", 0),
    "thank_you": ("Send a thank-you note", 1),
    # Queued by the app, for a recruiter who replied once and then went quiet.
    "keep_warm": ("Keep in touch: one short note", 0),
}
KEEP_WARM_DAYS = 45     # silence, after a reply, before one keep-in-touch task

# --- the daily read (`daily.py`, `staffing schedule`) --------------------------
# Its words are your settings (`role_terms`, `role_skip` in settings.py), the
# same ones the Roles screen uses. STAFFING_ROLE_TERMS / _SKIP override them.
# The run starts at a random minute between these hours, local time, once a day.
DAILY_WINDOW = (7, 21)
# A missed or failed read (restart, no network) is made up within this, inside the window.
DAILY_RETRY_MINUTES = 60

# --- the day plan (`dayplan.py`, Today's "Your day") ---------------------------
# Minutes each kind of work gets in the plan. Rough on purpose: the plan says
# what comes first and roughly when, and a block that runs long just pushes
# the next one. A kind not named gets PLAN_DEFAULT_MINUTES.
PLAN_MINUTES = {"interview": 60, "call": 30, "thank_you": 10, "follow_up": 10,
                "outreach": 15, "check_in": 10, "keep_warm": 10, "research": 15,
                "apply": 30, "connect": 10}
PLAN_DEFAULT_MINUTES = 15
PLAN_PRACTICE_MINUTES = 30      # always kept, so practice is never what gets cut
PLAN_ROLES = 3                  # best new roles to apply to in one day
PLAN_REACH = 5                  # recruiters to write to in one block
PLAN_REACH_MINUTES = 6          # per recruiter
PLAN_BREAK_AFTER = 90           # minutes of work before a break
PLAN_BREAK_MINUTES = 10
PLAN_MAX_HOURS = 12
PLAN_PATTERN_MIN = 5            # replies needed before a weekday pattern is shown
# The Strategy page's weekly targets beside the applications goal you set. The
# app's own suggestion, shown as such: enough to keep every channel moving.
WEEK_TARGETS = {"recruiters": 10, "connections": 2, "practice": 5, "journal": 5}
HOURS_PER_YEAR = 2080   # 40 hours for 52 weeks: the usual rough conversion
# What `payterms.py` uses to put an hourly C2C rate beside a salary. Each is a
# stated assumption, shown on the page beside the figure it makes.
HOURS_PER_WEEK = 40
WORK_WEEKS = 48         # of 52: an hourly contract does not pay for time off
# The employer's half of Social Security (6.2%) and Medicare (1.45%), which
# you pay yourself on C2C or 1099. Applied to all of it: above the Social
# Security wage base the true figure is lower.
EMPLOYER_PAYROLL_TAX = 0.0765
MAX_PAY = 10_000_000    # dollars; past this it is a typing mistake
# A new role is worth a notice at this fit, when its post names this many
# skills. Set from the owner's 854 real roles on 2026-12-13: at 50 percent the
# notice said 477, which is not a notice. At 70 percent of 6 or more skills it
# is about one role in eight.
FIT_NOTICE = 70
FIT_NOTICE_SKILLS = 6
RATE_MIN_FIRMS = 5      # below this many firms written to, a rate is noise
TASK_MAX_DAYS = 120     # a task further out than this is a typing mistake
FOLLOW_UP_DAYS = 6      # 5-7 business days, the guide's one-and-only chase
MAX_FOLLOW_UPS = 1      # "after that, move on" — the tracker enforces it

# --- who is a mega-generalist (guide section 3, tier 2) ----------------------
MEGA_FIRMS = {
    "allegis group", "randstad", "adecco", "manpowergroup", "manpower",
    "robert half", "kelly services", "insight global", "aerotek", "teksystems",
    "kforce", "adia", "hays", "korn ferry", "spherion", "express employment professionals",
}

# --- consulting firms that hire directly (tier 4) ---------------------------
CONSULTING_HINTS = {
    "accenture", "deloitte", "mckinsey", "bcg", "boston consulting", "bain",
    "slalom", "cognizant", "infosys", "capgemini", "pwc", "kpmg", "ey",
    "booz allen", "ibm consulting", "tata consultancy", "wipro", "hcl",
}

# --- field profiles: which categories are "my specialists" ------------------
# The key is what you set as your field; the values are matched case-insensitively
# as whole words against the spreadsheet's Category column (`tiers._has`).
FIELDS = {
    # "it" alone, as a whole word: the sheet writes "IT Staffing", "IT / Digital
    # Staffing" and "Finance/Accounting/IT/HR". "it staffing" and "it/" missed
    # the second form and left fourteen IT firms in tier 3.
    "it": ["it", "technology", "tech", "software", "engineering staffing"],
    "finance": ["finance", "accounting", "audit", "banking"],
    "healthcare": ["healthcare", "nursing", "medical", "clinical", "locum"],
    "engineering": ["engineering", "manufacturing", "industrial", "skilled trades"],
    "legal": ["legal", "law"],
    "marketing": ["marketing", "creative", "digital"],
    "hr": ["human resources", "hr ", "talent"],
    "science": ["scientific", "life sciences", "biotech", "pharma"],
}
DEFAULT_FIELD = "it"
