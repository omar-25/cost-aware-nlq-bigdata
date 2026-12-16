"""Conditions C (linking + one cheap call), D (linking + k cheap samples + voting)
and E (D + escalation)."""
from src.pipeline import GenerationInput, build_prompt, extract_sql, load_schema

from .aggregator import Candidate, aggregate
from .config import Config
from .coordinator import Coordinator
from .cost import summarise
from .escalation import escalation_reason
from .interfaces import LLMRequest, Question, SQLExecutor
from .linking import link_tables
from .selection import choose_k

CONDITIONS = ("C", "D", "E")


def sql_from(text: str) -> str:
    """Member 2's extraction, as in A/B: plain SQL or one fenced block, else no SQL."""
    try:
        return extract_sql(text)
    except ValueError:
        return ""


class Pipeline:
    def __init__(self, config: Config, coordinator: Coordinator, executor: SQLExecutor,
                 schemas: dict[str, dict]):
        self.config, self.coordinator = config, coordinator
        self.executor, self.schemas = executor, schemas

    def prompt(self, q: Question, tables) -> str:
        """Member 2's prompt; `tables=None` gives the full schema, as in A/B."""
        schema = load_schema(self.executor.path(q.db_id), table_names=tables)
        return build_prompt(GenerationInput(q.question_id, q.db_id, q.question, q.evidence), schema)

    def run(self, q: Question, condition: str) -> dict:
        if condition not in CONDITIONS:
            raise ValueError(f"condition must be one of {CONDITIONS}")
        cfg, schema = self.config, self.schemas[q.db_id]

        link = link_tables(q, schema, self.coordinator, cfg)
        prompt = self.prompt(q, link.tables)
        if condition == "C":
            # The same request as D's first sample (cheap model, temperature 0), so C
            # reuses D's cached call: C is exactly "D with k=1 and no vote".
            k, k_reason = 1, "condition C: one cheap call"
            model = cfg.voting_pool[0]
            request = LLMRequest(model, prompt, cfg.first_temperature, cfg.max_tokens, sample_index=0)
            generated = [(model, self.coordinator.call(request, "generation"))]
        else:
            k, k_reason = choose_k(link, cfg)
            generated = self.coordinator.generate(prompt, k)

        candidates = []
        for i, (model, call) in enumerate(generated):
            sql = sql_from(call.text)
            candidates.append(Candidate(i, model, cfg.models[model].family, sql,
                                        self.executor.execute(q.db_id, sql)))
        vote = aggregate(candidates)
        final = vote.winner or candidates[0]
        sql = final.sql

        events = [*link.call.events, *(e for _, call in generated for e in call.events)]
        sql_time = sum(c.result.latency_s for c in candidates)
        # Critical path: candidates run in parallel, so only the slowest one counts.
        latency = link.call.latency_s + max(c.latency_s for _, c in generated)

        # Logged for D too: it shows which questions E would have escalated.
        reason = escalation_reason(vote)
        escalated = condition == "E" and reason is not None
        strong_sql = None
        if escalated:
            # Full schema: a table missed by linking may be why the candidates disagree.
            call = self.coordinator.call(
                LLMRequest(cfg.strong_model, self.prompt(q, None), 0.0,
                           cfg.strong_max_tokens), "escalation")
            events += call.events
            latency += call.latency_s
            strong_sql = sql_from(call.text)
            strong = self.executor.execute(q.db_id, strong_sql)
            sql_time += strong.latency_s
            if strong.ok or vote.winner is None:  # otherwise keep the cheap answer
                sql = strong_sql

        status, correct = self.executor.score(q, sql)
        return {
            "question_id": q.question_id,
            "condition": condition,
            "db_id": q.db_id,
            "difficulty": q.difficulty,
            "sql": sql,
            "correct": correct,
            "status": status,
            **summarise(events, cfg.models),
            "latency_s": round(latency + sql_time, 4),
            "sql_time_s": round(sql_time, 4),
            "k": k,
            "k_reason": k_reason,
            "linked_tables": list(link.tables),
            "linking_fallback": link.fallback_reason,
            "votes": vote.votes,
            "n_valid": vote.n_valid,
            "n_groups": vote.n_groups,
            "escalated": escalated,
            "escalation_reason": reason,
            "strong_sql": strong_sql,
            "candidates": [{"model": c.model, "sql": c.sql, "ok": c.result.ok,
                            "error": c.result.error, "n_rows": len(c.result.rows)}
                           for c in candidates],
            "config_id": cfg.config_id(),
        }
