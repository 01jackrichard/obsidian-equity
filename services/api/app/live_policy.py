"""Server-side permission checks for new live exposure, never protective exits."""
from .config import settings


def live_entry_denial(config, account):
    if config.mode != 'live':
        return None
    if not settings.live_trading_enabled:
        return 'Live trading is disabled by the server.'
    if not settings.execution_journal_ready:
        return 'Live entry cutover is incomplete (EXECUTION_JOURNAL_READY=false).'
    if account is None or account.disabled:
        return 'An active account is required for live trading.'
    if account.role != 'owner' and not settings.external_user_live_trading_enabled:
        return 'External-user live trading is disabled by the server.'
    if config.market != 'equity' or config.exchange != 'NSE':
        if not settings.live_fo_enabled:
            return 'Live derivatives trading is disabled by the server.'
    return None
