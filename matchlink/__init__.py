"""MatchLink 2 core: company name standardization, Company IDs, size/turnover bands."""

from .bands import (
    EMPLOYEE_BANDS,
    REVENUE_BANDS,
    standardize_employee_size,
    standardize_turnover,
)
from .hygiene import clean_email, clean_linkedin, clean_phone, detect_columns
from .ids import CompanyRegistry
from .names import (
    clean_company_name,
    company_key,
    standardize_company_name,
    standardize_legal_suffixes,
)
from .pipeline import FormatOptions, FormatResult, get_column_letter, run_pipeline

__version__ = "2.0.0"

__all__ = [
    "EMPLOYEE_BANDS",
    "REVENUE_BANDS",
    "CompanyRegistry",
    "FormatOptions",
    "FormatResult",
    "clean_company_name",
    "clean_email",
    "clean_linkedin",
    "clean_phone",
    "company_key",
    "detect_columns",
    "get_column_letter",
    "run_pipeline",
    "standardize_company_name",
    "standardize_employee_size",
    "standardize_legal_suffixes",
    "standardize_turnover",
]
