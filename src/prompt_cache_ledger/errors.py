"""Error types for prompt-cache-ledger."""


class LedgerError(Exception):
    """Base error for user-visible failures."""


class ConfigError(LedgerError):
    """Raised when a configuration file is invalid."""


class InputError(LedgerError):
    """Raised when an input file cannot be parsed."""
