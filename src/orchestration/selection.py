"""Code rules: schema-linking output -> number of cheap candidates."""
from .config import Config
from .linking import LinkingOutput


def choose_k(link: LinkingOutput, config: Config) -> tuple[int, str]:
    """Return (k, reason)."""
    n = len(link.tables)
    if link.fallback_reason:
        return config.k_large, "linking failed, full schema in use"
    if n >= config.large_min_tables:
        return config.k_large, f"{n} tables kept"
    if link.max_path_length >= config.large_min_path:
        return config.k_large, f"join path length {link.max_path_length}"
    if link.n_columns >= config.large_min_columns:
        return config.k_large, f"{link.n_columns} columns kept"
    if n <= config.small_max_tables:
        return config.k_small, f"{n} table kept"
    return config.k_medium, f"{n} tables kept"
