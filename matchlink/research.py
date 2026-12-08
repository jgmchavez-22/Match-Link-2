"""
Online lookup for blank Employee Size, Turnover and Industry.

Two providers, tried in order for each company:

* WikidataResearcher: free and needs no key. Accepts a Wikidata item only when
  its name or alias gives exactly the same company key as the lot's company,
  so it never guesses between look-alike names. Good for large and listed
  companies; most small companies are not on Wikidata.
* ClaudeResearcher: Claude with web search. Needs Anthropic credentials
  (``ant auth login`` or ANTHROPIC_API_KEY) and costs money per company. Told
  to report only figures it found on a page, with the URL, and to leave a
  field blank rather than estimate.

Every researched value still goes through the same bracket rules as typed
values (fits one bracket or it is flagged), and every filled cell is flagged
"verify" with its source URL. Results are cached per company on disk so a
re-run does not look the same company up again.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .industry import INDUSTRIES, standardize_industry
from .names import company_key

FIELDS = ("employee_size", "turnover", "industry")
USER_AGENT = "MatchLink2/2.0 (company data formatter)"
CACHE_TTL_DAYS = 90


@dataclass
class ResearchResult:
    employees: str = ""  # as found, e.g. "12,000"
    revenue: str = ""  # as found, with currency, e.g. "USD 1.2 billion"
    industry: str = ""  # as found, e.g. "Computer software"
    sources: dict[str, str] = field(default_factory=dict)  # field -> URL
    provider: dict[str, str] = field(default_factory=dict)  # field -> provider
    error: str = ""

    def has(self, f: str) -> bool:
        return bool(
            {
                "employee_size": self.employees,
                "turnover": self.revenue,
                "industry": self.industry,
            }[f]
        )

    def merge(self, other: ResearchResult, need: set[str]) -> None:
        """Fill only fields still missing, keeping the first provider's value."""
        for f, attr in (
            ("employee_size", "employees"),
            ("turnover", "revenue"),
            ("industry", "industry"),
        ):
            if f in need and not self.has(f) and other.has(f):
                setattr(self, attr, getattr(other, attr))
                if other.sources.get(f):
                    self.sources[f] = other.sources[f]
                self.provider[f] = other.provider.get(f, "")
        if other.error:
            self.error = "; ".join(x for x in (self.error, other.error) if x)


class Researcher(Protocol):
    name: str

    def lookup(
        self, company: str, country: str | None, need: set[str]
    ) -> ResearchResult: ...


# --------------------------------------------------------------------------
# Wikidata
# --------------------------------------------------------------------------

WIKIDATA_API = "https://www.wikidata.org/w/api.php"


_HTTP_LOCK = threading.Lock()
_HTTP_MIN_GAP = 0.5  # seconds between Wikidata requests (be polite, avoid 429)
_http_last = [0.0]


def _http_json(url: str, params: dict[str, str], timeout: float = 20) -> Any:
    """GET JSON, one request at a time, retrying 429/503 with backoff."""
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{url}?{q}", headers={"User-Agent": USER_AGENT})
    for attempt in range(4):
        with _HTTP_LOCK:
            wait = _HTTP_MIN_GAP - (time.monotonic() - _http_last[0])
            if wait > 0:
                time.sleep(wait)
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                if exc.code not in (429, 503) or attempt == 3:
                    raise
                retry = exc.headers.get("Retry-After", "")
                delay = (
                    min(float(retry), 30.0) if retry.isdigit() else 2.0 * (attempt + 1)
                )
                time.sleep(delay)
            finally:
                _http_last[0] = time.monotonic()
    raise RuntimeError("unreachable")


def _latest(claims: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Preferred-rank claim if any, else the one with the latest P585 date."""
    usable = [
        c
        for c in claims
        if c.get("rank") != "deprecated"
        and c.get("mainsnak", {}).get("snaktype") == "value"
    ]
    if not usable:
        return None
    preferred = [c for c in usable if c.get("rank") == "preferred"]
    pool = preferred or usable

    def when(c: dict[str, Any]) -> str:
        q = c.get("qualifiers", {}).get("P585", [])
        try:
            return q[0]["datavalue"]["value"]["time"]
        except (IndexError, KeyError, TypeError):
            return ""

    return max(pool, key=when)


def _year(c: dict[str, Any]) -> str:
    try:
        return c["qualifiers"]["P585"][0]["datavalue"]["value"]["time"][1:5]
    except (KeyError, IndexError, TypeError):
        return ""


class WikidataResearcher:
    name = "Wikidata"

    def __init__(self, fetch=_http_json) -> None:
        self._fetch = fetch

    def _entities(self, ids: list[str], props: str) -> dict[str, Any]:
        if not ids:
            return {}
        data = self._fetch(
            WIKIDATA_API,
            {
                "action": "wbgetentities",
                "ids": "|".join(ids),
                "props": props,
                "languages": "en",
                "format": "json",
            },
        )
        return data.get("entities", {})

    def lookup(
        self, company: str, country: str | None, need: set[str]
    ) -> ResearchResult:
        res = ResearchResult()
        target = company_key(company)
        if not target:
            return res
        hits = self._fetch(
            WIKIDATA_API,
            {
                "action": "wbsearchentities",
                "search": company,
                "language": "en",
                "type": "item",
                "limit": "7",
                "format": "json",
            },
        ).get("search", [])
        ids = [h["id"] for h in hits if "id" in h]
        ents = self._entities(ids, "labels|aliases|claims")
        matches = []
        for qid in ids:
            e = ents.get(qid, {})
            names = [e.get("labels", {}).get("en", {}).get("value", "")]
            names += [a.get("value", "") for a in e.get("aliases", {}).get("en", [])]
            if any(company_key(nm) == target for nm in names if nm):
                claims = e.get("claims", {})
                if any(p in claims for p in ("P1128", "P2139", "P452")):
                    matches.append((qid, claims))
        if len(matches) != 1:
            if len(matches) > 1:
                res.error = f"Wikidata: {len(matches)} items share this name; skipped"
            return res
        qid, claims = matches[0]
        url = f"https://www.wikidata.org/wiki/{qid}"

        if "employee_size" in need:
            c = _latest(claims.get("P1128", []))
            if c:
                amt = str(c["mainsnak"]["datavalue"]["value"]["amount"]).lstrip("+")
                yr = _year(c)
                res.employees = f"{amt}" + (f" ({yr})" if yr else "")
                res.sources["employee_size"] = url
                res.provider["employee_size"] = self.name

        if "turnover" in need:
            c = _latest(claims.get("P2139", []))
            if c:
                val = c["mainsnak"]["datavalue"]["value"]
                amt = str(val["amount"]).lstrip("+")
                unit_qid = str(val.get("unit", "")).rsplit("/", 1)[-1]
                code = ""
                if unit_qid.startswith("Q"):
                    ue = self._entities([unit_qid], "claims").get(unit_qid, {})
                    for cc in ue.get("claims", {}).get("P498", []):
                        try:
                            code = cc["mainsnak"]["datavalue"]["value"]
                            break
                        except (KeyError, TypeError):
                            continue
                yr = _year(c)
                res.revenue = f"{code or 'UNKNOWN-CURRENCY'} {amt}" + (
                    f" ({yr})" if yr else ""
                )
                res.sources["turnover"] = url
                res.provider["turnover"] = self.name

        if "industry" in need:
            ind_ids = []
            for c in claims.get("P452", []):
                try:
                    ind_ids.append(c["mainsnak"]["datavalue"]["value"]["id"])
                except (KeyError, TypeError):
                    continue
            labels = self._entities(ind_ids[:5], "labels")
            texts = [
                labels.get(i, {}).get("labels", {}).get("en", {}).get("value", "")
                for i in ind_ids[:5]
            ]
            texts = [t for t in texts if t]
            pick = next(
                (t for t in texts if standardize_industry(t)[0]),
                texts[0] if texts else "",
            )
            if pick:
                res.industry = pick
                res.sources["industry"] = url
                res.provider["industry"] = self.name
        return res


# --------------------------------------------------------------------------
# Claude with web search
# --------------------------------------------------------------------------

CLAUDE_MODEL = "claude-opus-5-5"

_SYSTEM = (
    "You research B2B company facts for a data team. Use web search to find, for "
    "the one company named, its current employee headcount, its latest annual "
    "revenue, and its industry. Rules:\n"
    "- Report only what a page you actually found states. Never estimate, infer "
    "or round into a range yourself. If you can't find a fact, leave that field "
    "as an empty string.\n"
    "- Make sure the page is about this exact company (check the country when "
    "one is given); a similarly named company in another country does not count.\n"
    "- Keep revenue in the currency the source uses, with the currency code and "
    "the fiscal year, e.g. 'USD 1.2 billion (FY2024)' or 'PHP 5 billion (2023)'.\n"
    "- Headcount as the source gives it, e.g. '12,000' or '201-500'.\n"
    "- Industry in a few words, e.g. 'Cybersecurity software'.\n"
    "- Prefer the company's own site or annual report, then LinkedIn, then "
    "business directories.\n"
    "- When done, call report_company_facts exactly once with the URL of the "
    "page each fact came from."
)

_REPORT_TOOL = {
    "name": "report_company_facts",
    "description": "Report the facts found for the company, one source URL "
    "per fact. "
    "Use empty strings for anything not found.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "employee_count": {"type": "string"},
            "employee_source_url": {"type": "string"},
            "annual_revenue": {"type": "string"},
            "revenue_source_url": {"type": "string"},
            "industry": {"type": "string"},
            "industry_source_url": {"type": "string"},
            "notes": {"type": "string"},
        },
        "required": [
            "employee_count",
            "employee_source_url",
            "annual_revenue",
            "revenue_source_url",
            "industry",
            "industry_source_url",
            "notes",
        ],
        "additionalProperties": False,
    },
}


def claude_configured() -> bool:
    """True when Anthropic credentials look present (key, token or ant profile)."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").is_dir()


class ClaudeResearcher:
    name = "Claude web search"

    def __init__(
        self,
        client: Any = None,
        model: str = CLAUDE_MODEL,
        max_searches: int = 5,
        effort: str = "medium",
    ) -> None:
        if client is None:
            import anthropic  # optional dependency

            client = anthropic.Anthropic()
        self.client = client
        self.model = model
        self.max_searches = max_searches
        self.effort = effort

    def lookup(
        self, company: str, country: str | None, need: set[str]
    ) -> ResearchResult:
        res = ResearchResult()
        wanted = {
            "employee_size": "employee headcount",
            "turnover": "annual revenue",
            "industry": "industry",
        }
        ask = ", ".join(wanted[f] for f in FIELDS if f in need)
        where = f" in {country}" if country else ""
        messages: list[dict[str, Any]] = [
            {
                "role": "user",
                "content": f"Company: {company}{where}\nFind: {ask}.",
            }
        ]
        tools = [
            {
                "type": "web_search_20260209",
                "name": "web_search",
                "max_uses": self.max_searches,
            },
            _REPORT_TOOL,
        ]
        try:
            import anthropic
        except ImportError:  # pragma: no cover - only without the package
            anthropic = None
        nudged = False
        try:
            for _ in range(8):
                resp = self.client.beta.messages.create(
                    model=self.model,
                    max_tokens=16000,
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                    output_config={"effort": self.effort},
                    system=_SYSTEM,
                    tools=tools,
                    messages=messages,
                )
                if resp.stop_reason == "refusal":
                    res.error = "Claude declined this lookup"
                    return res
                report = next(
                    (
                        b
                        for b in resp.content
                        if getattr(b, "type", "") == "tool_use"
                        and getattr(b, "name", "") == "report_company_facts"
                    ),
                    None,
                )
                if report is not None:
                    return self._from_report(dict(report.input), need)
                messages.append({"role": "assistant", "content": resp.content})
                if resp.stop_reason == "pause_turn":
                    continue
                if nudged:
                    break
                messages.append(
                    {
                        "role": "user",
                        "content": "Call report_company_facts now with what you found.",
                    }
                )
                nudged = True
            res.error = "Claude did not report results"
        except Exception as exc:  # noqa: BLE001 - reported per company, run continues
            kind = type(exc).__name__
            if anthropic is not None and isinstance(exc, anthropic.AuthenticationError):
                res.error = "Claude lookup failed: credentials rejected"
            elif anthropic is not None and isinstance(exc, anthropic.RateLimitError):
                res.error = "Claude lookup failed: rate limited"
            elif anthropic is not None and isinstance(
                exc, anthropic.APIConnectionError
            ):
                res.error = "Claude lookup failed: network error"
            else:
                res.error = f"Claude lookup failed: {kind}"
        return res

    def _from_report(self, r: dict[str, Any], need: set[str]) -> ResearchResult:
        res = ResearchResult()
        pairs = [
            ("employee_size", "employees", "employee_count", "employee_source_url"),
            ("turnover", "revenue", "annual_revenue", "revenue_source_url"),
            ("industry", "industry", "industry", "industry_source_url"),
        ]
        for f, attr, key, src in pairs:
            val = str(r.get(key, "") or "").strip()
            url = str(r.get(src, "") or "").strip()
            # No source URL means no fact: never accept an unsourced number.
            if f in need and val and url.startswith("http"):
                setattr(res, attr, val)
                res.sources[f] = url
                res.provider[f] = self.name
        return res


# --------------------------------------------------------------------------
# Orchestration + cache
# --------------------------------------------------------------------------


@dataclass
class ResearchRequest:
    key: str
    company: str
    country: str | None
    need: set[str]


class ResearchCache:
    def __init__(self, path: str | Path | None) -> None:
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self.data: dict[str, Any] = {}
        if self.path and self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.data = {}

    def get(self, provider: str, key: str) -> ResearchResult | None:
        hit = self.data.get(f"{provider}|{key}")
        if not hit or time.time() - hit.get("t", 0) > CACHE_TTL_DAYS * 86400:
            return None
        r = hit["r"]
        return ResearchResult(
            r.get("employees", ""),
            r.get("revenue", ""),
            r.get("industry", ""),
            r.get("sources", {}),
            r.get("provider", {}),
            "",
        )

    def put(self, provider: str, key: str, res: ResearchResult) -> None:
        if res.error:
            return  # don't cache failures
        with self._lock:
            self.data[f"{provider}|{key}"] = {"t": time.time(), "r": asdict(res)}

    def save(self) -> None:
        if not self.path:
            return
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data), encoding="utf-8")
            tmp.replace(self.path)


def research_companies(
    requests: list[ResearchRequest],
    researchers: list[Researcher],
    cache: ResearchCache | None = None,
    workers: int = 4,
) -> dict[str, ResearchResult]:
    """Look up each company with each researcher in order; later ones fill gaps."""
    cache = cache or ResearchCache(None)

    def one(req: ResearchRequest) -> tuple[str, ResearchResult]:
        total = ResearchResult()
        for r in researchers:
            missing = {f for f in req.need if not total.has(f)}
            if not missing:
                break
            got = cache.get(r.name, req.key)
            if got is None:
                try:
                    got = r.lookup(req.company, req.country, set(FIELDS))
                except Exception as exc:  # noqa: BLE001
                    got = ResearchResult(
                        error=f"{r.name} lookup failed: {type(exc).__name__}"
                    )
                cache.put(r.name, req.key, got)
            total.merge(got, missing)
        return req.key, total

    out: dict[str, ResearchResult] = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for key, res in pool.map(one, requests):
            out[key] = res
    cache.save()
    return out


def build_researchers(providers: list[str]) -> tuple[list[Researcher], list[str]]:
    """Make researchers by name. Returns (researchers, problems)."""
    out: list[Researcher] = []
    problems: list[str] = []
    for p in providers:
        p = p.strip().lower()
        if p == "wikidata":
            out.append(WikidataResearcher())
        elif p == "claude":
            if not claude_configured():
                problems.append(
                    "Claude web search skipped: no Anthropic credentials "
                    "(run `ant auth login` or set ANTHROPIC_API_KEY)"
                )
                continue
            try:
                out.append(ClaudeResearcher())
            except Exception as exc:  # noqa: BLE001
                problems.append(f"Claude web search unavailable: {type(exc).__name__}")
        elif p:
            problems.append(f"Unknown research provider '{p}'")
    return out, problems


__all__ = [
    "FIELDS",
    "INDUSTRIES",
    "ClaudeResearcher",
    "ResearchCache",
    "ResearchRequest",
    "ResearchResult",
    "WikidataResearcher",
    "build_researchers",
    "claude_configured",
    "research_companies",
]
