"""
The G9 "AI Checklists & Gems" as deterministic MatchLink 2 checks.

* Contact Verification (Claude / AGY .md): checks each email and LinkedIn URL
  and flags unclear rows for a person to look at. It never deletes or rewrites
  a contact. Checks: email format, personal (free-mail) domain, role mailbox
  (info@, sales@...), email domain vs the company's domain or name, name vs
  email, optional DNS mail-server (MX) lookup, LinkedIn profile URL vs name.
  It does not log in to LinkedIn or send test emails.
* Job Title Screener (Gemini Gem): sorts titles into Target / Not target /
  Review using an approved exact-title list (the VLOOKUP list), excluded
  keywords and optional target keywords. Following the Gem's Deputy/Assistant
  rule, "Assistant X" and "Deputy X" count as targets when X is approved.
  Job titles themselves are never changed, so VLOOKUPs on them keep working.

The other three checklists already live elsewhere in MatchLink 2:
Master List Cleanup = Auto-Unzip merge + DNC screen; Company Revenue Finder =
Turnover (Std), 5 fixed tiers; Company Size Finder = Employee Size (Std),
8 bands, with source links when researched online.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

FREE_MAIL = {
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "yahoo.com.sg",
    "yahoo.com.my",
    "yahoo.co.uk",
    "yahoo.co.in",
    "ymail.com",
    "hotmail.com",
    "hotmail.co.uk",
    "outlook.com",
    "live.com",
    "msn.com",
    "icloud.com",
    "me.com",
    "mac.com",
    "aol.com",
    "protonmail.com",
    "proton.me",
    "gmx.com",
    "gmx.de",
    "mail.com",
    "yandex.com",
    "yandex.ru",
    "qq.com",
    "163.com",
    "126.com",
    "sina.com",
    "naver.com",
    "rediffmail.com",
    "zoho.com",
    "singnet.com.sg",
    "pacific.net.sg",
    "bigpond.com",
    "optusnet.com.au",
    "web.de",
    "free.fr",
    "orange.fr",
}
ROLE_MAILBOXES = {
    "info",
    "sales",
    "admin",
    "contact",
    "contactus",
    "enquiry",
    "enquiries",
    "inquiry",
    "hello",
    "hr",
    "careers",
    "jobs",
    "support",
    "help",
    "office",
    "marketing",
    "accounts",
    "finance",
    "billing",
    "noreply",
    "no-reply",
    "reception",
    "general",
    "mail",
    "team",
    "service",
    "customerservice",
}
# Words that say nothing about which company a domain belongs to
_GENERIC = {
    "pte",
    "ltd",
    "limited",
    "inc",
    "corp",
    "corporation",
    "co",
    "company",
    "sdn",
    "bhd",
    "pvt",
    "llc",
    "plc",
    "gmbh",
    "group",
    "holdings",
    "holding",
    "the",
    "and",
    "of",
    "international",
    "global",
    "services",
    "solutions",
    "technologies",
    "technology",
    "systems",
    "asia",
    "pacific",
    "singapore",
    "malaysia",
}
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_LI_PROFILE = re.compile(r"linkedin\.com/(?:in|pub)/([^/?#\s]+)", re.IGNORECASE)
_SECOND_LEVEL = {"co", "com", "net", "org", "gov", "edu", "ac", "or", "ne"}


def _tokens(*vals: Any) -> list[str]:
    out: list[str] = []
    for v in vals:
        for t in re.split(r"[^a-z0-9]+", str(v or "").lower()):
            if len(t) >= 2 and t not in out:
                out.append(t)
    return out


def base_domain(value: Any) -> str:
    """Registrable domain: 'https://www.apex.com.sg/x' -> 'apex.com.sg'."""
    v = str(value or "").strip().lower()
    if "@" in v:
        v = v.rsplit("@", 1)[1]
    v = re.sub(r"^[a-z]+://", "", v).split("/")[0].split(":")[0]
    v = re.sub(r"^www\d?\.", "", v)
    parts = [p for p in v.split(".") if p]
    if len(parts) < 2:
        return v
    if len(parts) >= 3 and parts[-2] in _SECOND_LEVEL and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _domain_label(domain: str) -> str:
    return domain.split(".")[0] if domain else ""


def domain_matches_company(domain: str, company: Any) -> bool:
    """Loose check that a domain plausibly belongs to the company name."""
    label = re.sub(r"[^a-z0-9]", "", _domain_label(domain))
    if not label:
        return False
    words = [t for t in _tokens(company) if t not in _GENERIC]
    if not words:
        return True  # nothing to compare against
    joined = "".join(words)
    initials = "".join(w[0] for w in words)
    if label in joined or joined.startswith(label) or label.startswith(joined[:6]):
        return True
    if len(initials) >= 2 and label.startswith(initials):
        return True
    return any(len(w) >= 3 and w in label for w in words)


def name_in_local_part(local: str, first: Any, last: Any, full: Any) -> bool:
    lp = re.sub(r"[^a-z]", "", local.lower())
    names = _tokens(first, last) or _tokens(full)
    names = [n for n in names if n.isalpha()]
    if not names or not lp:
        return True  # nothing to compare
    if any(len(n) >= 3 and n in lp for n in names):
        return True
    f, la = (names[0], names[-1]) if len(names) > 1 else (names[0], "")
    combos = {f[0] + la, la + f[0], f + (la[:1] if la else ""), f[0] + la[:1]}
    return any(
        c and len(c) >= 2 and (lp.startswith(c) or lp.endswith(c)) for c in combos
    )


class MxChecker:
    """Cached DNS lookups: does the email domain accept mail at all?"""

    def __init__(self, timeout: float = 3.0, resolver: Any = None) -> None:
        self.timeout = timeout
        self.cache: dict[str, bool | None] = {}
        self._resolver = resolver

    def _lookup(self, domain: str) -> bool | None:
        try:
            import dns.exception
            import dns.resolver
        except ImportError:  # pragma: no cover
            return None
        r = self._resolver or dns.resolver.Resolver()
        r.lifetime = self.timeout
        for rtype in ("MX", "A"):
            try:
                if r.resolve(domain, rtype):
                    return True
            except (
                dns.resolver.NXDOMAIN,
                dns.resolver.NoAnswer,
                dns.resolver.NoNameservers,
            ):
                continue
            except dns.exception.Timeout:
                return None  # unknown, not "bad"
            except Exception:
                return None
        return False

    def prefetch(self, domains: Iterable[str], workers: int = 16) -> None:
        todo = sorted({d for d in domains if d and d not in self.cache})
        if not todo:
            return
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for d, ok in zip(todo, ex.map(self._lookup, todo), strict=True):
                self.cache[d] = ok

    def has_mail(self, domain: str) -> bool | None:
        if domain not in self.cache:
            self.cache[domain] = self._lookup(domain)
        return self.cache[domain]


def check_email(
    email: Any,
    *,
    first: Any = "",
    last: Any = "",
    full: Any = "",
    company: Any = "",
    company_domain: Any = "",
    mx: MxChecker | None = None,
) -> tuple[str, list[str]]:
    """Returns (status, notes). Status: '', OK, Check, Invalid."""
    e = str(email or "").strip().lower()
    if not e:
        return "", []
    if not _EMAIL_RE.match(e):
        return "Invalid", ["email format is invalid"]
    local, dom = e.rsplit("@", 1)
    notes: list[str] = []
    if dom in FREE_MAIL:
        notes.append(f"personal email domain ({dom})")
    if local.split("+")[0] in ROLE_MAILBOXES:
        notes.append(f"role mailbox ({local}@), not a person")
    bd = base_domain(dom)
    cd = base_domain(company_domain) if str(company_domain or "").strip() else ""
    if dom not in FREE_MAIL:
        if cd and bd != cd and _domain_label(bd) != _domain_label(cd):
            notes.append(f"email domain {bd} differs from company domain {cd}")
        elif not cd and company and not domain_matches_company(bd, company):
            notes.append(f"email domain {bd} does not look like the company name")
    if local.split("+")[0] not in ROLE_MAILBOXES and not name_in_local_part(
        local, first, last, full
    ):
        notes.append("contact name not found in the email")
    if mx is not None and mx.has_mail(dom) is False:
        return "Invalid", [*notes, f"{dom} has no mail server"]
    return ("Check" if notes else "OK"), notes


def check_linkedin(
    url: Any, *, first: Any = "", last: Any = "", full: Any = ""
) -> tuple[str, list[str]]:
    """Returns (status, notes). Status: '', OK, Check, Invalid."""
    u = str(url or "").strip()
    if not u:
        return "", []
    m = _LI_PROFILE.search(u)
    if not m:
        if "linkedin.com/company/" in u.lower():
            return "Invalid", ["LinkedIn link is a company page, not a person"]
        return "Invalid", ["not a LinkedIn profile URL (linkedin.com/in/...)"]
    slug = re.sub(r"[^a-z]", "", m.group(1).lower())
    names = [n for n in (_tokens(first, last) or _tokens(full)) if n.isalpha()]
    if (
        names
        and not any(len(n) >= 3 and n in slug for n in names)
        and not (len(names) > 1 and slug.startswith(names[0][0] + names[-1][:3]))
    ):
        return "Check", ["contact name not found in the LinkedIn URL"]
    return "OK", []


# ------------------------------------------------------------- titles ----


def _norm_title(t: Any) -> str:
    return re.sub(r"\s+", " ", str(t or "").strip().strip(".,;:-").lower())


# lot-cleaner's exclusions minus "assistant": the Gem's Deputy/Assistant rule
# counts "Assistant Manager" as a Manager-level match.
DEFAULT_EXCLUDED = ["intern", "student", "retired"]
# "Assistant IT Manager" / "Deputy IT Manager" -> "IT Manager". Not "Assistant to
# the CEO": that is a support role, not a level, so it is left for review.
_DEPUTY = re.compile(r"^(?:assistant|asst\.?|deputy|dy\.?)\s+(?!to\b)(.+)$")


@dataclass
class TitleScreener:
    approved: list[str] = field(default_factory=list)  # exact titles (VLOOKUP list)
    excluded: list[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDED))
    target_keywords: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._exact = {_norm_title(t) for t in self.approved if _norm_title(t)}
        self._ex = [
            (k, re.compile(rf"\b{re.escape(_norm_title(k))}\b"))
            for k in self.excluded
            if _norm_title(k)
        ]
        self._tk = [
            (k, re.compile(rf"\b{re.escape(_norm_title(k))}\b"))
            for k in self.target_keywords
            if _norm_title(k)
        ]

    @property
    def active(self) -> bool:
        return bool(self._exact or self._ex or self._tk)

    def screen(self, title: Any) -> str:
        t = _norm_title(title)
        if not t:
            return ""
        if t in self._exact:
            return "Target (approved title)"
        m = _DEPUTY.match(t)
        if m and m.group(1) in self._exact:
            return "Target (assistant/deputy of approved title)"
        for k, rx in self._ex:
            if rx.search(t):
                return f"Not target (excluded: {k})"
        for k, rx in self._tk:
            if rx.search(t):
                return f"Target (keyword: {k})"
        return "Review"


def parse_list(text: Any) -> list[str]:
    """One entry per line; blank lines and # comments are ignored."""
    out: list[str] = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and line not in out:
            out.append(line)
    return out
