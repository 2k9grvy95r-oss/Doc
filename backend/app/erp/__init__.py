"""Leesverbinding met het ERP (Adequat op Progress OpenEdge).

De DoC-app schrijft nooit naar het ERP. Er zijn twee bronnen:
- DemoErp: vaste testgegevens, voor ontwikkeling en tests zonder ERP.
- OdbcErp: de echte Progress-databank via ODBC, alleen lezen.
"""

from functools import lru_cache

from ..config import get_settings
from .base import ErpSource
from .demo import DemoErp


@lru_cache
def get_erp() -> ErpSource:
    settings = get_settings()
    if settings.erp_mode == "odbc":
        from .odbc import OdbcErp

        return OdbcErp(
            connection_string=settings.erp_odbc_connection,
            company=settings.erp_company,
            schema=settings.erp_schema,
            adeq_connection_string=settings.erp_adeq_connection,
            language=settings.erp_language,
            spec_group_type=settings.erp_spec_group_type,
            package_unit=settings.erp_package_unit,
            mnf_type=settings.erp_mnf_type,
            mnf_closed_status=settings.erp_mnf_closed_status,
            po_closed_statuses=settings.erp_po_closed_statuses,
            po_lookback_days=settings.erp_po_lookback_days,
            order_closed_statuses=settings.erp_order_closed_statuses,
            quote_closed_statuses=settings.erp_quote_closed_statuses,
            cache_file=settings.erp_cache_file,
        )
    return DemoErp()


__all__ = ["ErpSource", "get_erp"]
