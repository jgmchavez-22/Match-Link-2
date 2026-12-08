"""MatchLink 2 core: company names, Company IDs, size/turnover/industry, research."""

from .bands import (
    EMPLOYEE_BANDS,
    REVENUE_BANDS,
    standardize_employee_size,
    standardize_turnover,
)
from .hygiene import clean_email, clean_linkedin, clean_phone, detect_columns
from .ids import CompanyRegistry
from .industry import INDUSTRIES, standardize_industry
from .names import (
    clean_company_name,
    company_key,
    standardize_company_name,
    standardize_legal_suffixes,
)
from .pipeline import FormatOptions, FormatResult, get_column_letter, run_pipeline
from .research import (
    ClaudeResearcher,
    ResearchResult,
    WikidataResearcher,
    research_companies,
)

__version__ = "2.2.0"

__all__ = [
    "EMPLOYEE_BANDS",
    "INDUSTRIES",
    "REVENUE_BANDS",
    "ClaudeResearcher",
    "CompanyRegistry",
    "FormatOptions",
    "FormatResult",
    "ResearchResult",
    "WikidataResearcher",
    "clean_company_name",
    "clean_email",
    "clean_linkedin",
    "clean_phone",
    "company_key",
    "detect_columns",
    "get_column_letter",
    "research_companies",
    "run_pipeline",
    "standardize_company_name",
    "standardize_employee_size",
    "standardize_industry",
    "standardize_legal_suffixes",
    "standardize_turnover",
]
