"""Models, list prices, free-tier limits, sampling rule. Edit here, nowhere else."""
import hashlib
from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class ModelSpec:
    name: str
    provider: str  # "groq" or "gemini"
    family: str  # used to mix the voting pool and to break ties
    usd_in: float  # list price per 1M input tokens
    usd_out: float  # list price per 1M output tokens, reasoning included
    rpm: int  # proactive throttle; real limits are per organisation/project
    tpm: int
    reasoning: str  # provider-specific effort level


# Prices and model availability read from the providers' pages on 2026-12-14:
#   https://console.groq.com/docs/models   https://console.groq.com/docs/rate-limits
#   https://ai.google.dev/gemini-api/docs/pricing
# Groq limits are the published free plan. Google does not publish free-tier
# numbers (they are shown in AI Studio), so the Gemini values are assumptions.
MODELS = {
    m.name: m
    for m in [
        # Plan: "a Qwen coder model if offered, otherwise Llama-3.1-8B". Neither is
        # available on Groq's free plan now, so the small open model is gpt-oss-20b.
        ModelSpec("openai/gpt-oss-20b", "groq", "gpt-oss", 0.17, 0.36, 30, 8_000, "low"),
        # Listed for comparison: dearer than the strong model below.
        ModelSpec("qwen/qwen3.8-27b", "groq", "qwen", 0.80, 4.00, 30, 8_000, "none"),
        ModelSpec("gemini-3.1-flash-lite", "gemini", "gemini", 0.25, 1.50, 10, 200_000, "minimal"),
        # $0.75/$3.75 holds through 2026-12-31; it doubles on 2027-01-01.
        ModelSpec("gemini-3.8-flash", "gemini", "gemini", 0.75, 3.75, 5, 200_000, "low"),
    ]
}


@dataclass(frozen=True)
class Config:
    # Sample i uses voting_pool[i % len(voting_pool)], so families alternate.
    voting_pool: tuple = ("openai/gpt-oss-20b", "gemini-3.1-flash-lite")
    linking_model: str = "gemini-3.1-flash-lite"
    strong_model: str = "gemini-3.8-flash"
    # Provisional thresholds; the plan takes the final ones from the EDA.
    k_small: int = 2
    k_medium: int = 3
    k_large: int = 5
    small_max_tables: int = 1
    large_min_tables: int = 4
    large_min_path: int = 3
    large_min_columns: int = 60
    first_temperature: float = 0.0
    resample_temperature: float = 0.7
    max_tokens: int = 1500
    strong_max_tokens: int = 4000
    timeout_s: float = 60.0
    max_attempts: int = 5
    backoff_base_s: float = 2.0
    max_wait_s: float = 90.0  # a longer Retry-After is treated as the daily limit
    sql_timeout_s: float = 30.0
    models: dict = field(default_factory=lambda: dict(MODELS))

    def config_id(self) -> str:
        """Stamped on every record so runs with different settings never mix.

        Only settings that can change an answer or its cost are included.
        """
        used = {*self.voting_pool, self.linking_model, self.strong_model}
        values = {k: v for k, v in asdict(self).items()
                  if k not in ("models", "timeout_s", "max_attempts", "backoff_base_s", "max_wait_s")}
        values["models"] = [(m, s.usd_in, s.usd_out, s.reasoning)
                            for m, s in sorted(self.models.items()) if m in used]
        return hashlib.sha256(repr(sorted(values.items())).encode()).hexdigest()[:10]
