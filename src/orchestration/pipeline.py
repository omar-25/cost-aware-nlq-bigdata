"""Conditions C (linking + one cheap call), D (linking + k cheap samples + voting)
and E (D + escalation)."""
from src.pipeline import GenerationInput, build_prompt, extract_sql, load_schema

from .aggregator import Candidate, aggregate, result_key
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


def _call_info(call) -> dict:
    done = call.events[-1]
    return {"latency_s": call.latency_s, "tokens_in": done.tokens_in, "tokens_out": done.tokens_out,
            "failed_attempts": len(call.events) - 1}


def _sample_info(request: LLMRequest) -> dict:
    return {"index": request.sample_index, "model": request.model,
            "temperature": request.temperature}


def _exec_info(result, preview: int = 20) -> dict:
    return {"ok": result.ok, "error": result.error, "n_rows": len(result.rows),
            "rows": [list(r) for r in result.rows[:preview]], "sql_latency_s": result.latency_s}


class Pipeline:
    def __init__(self, config: Config, coordinator: Coordinator, executor: SQLExecutor,
                 schemas: dict[str, dict]):
        self.config, self.coordinator = config, coordinator
        self.executor, self.schemas = executor, schemas

    def prompt(self, q: Question, tables) -> str:
        """Member 2's prompt; `tables=None` gives the full schema, as in A/B."""
        schema = load_schema(self.executor.path(q.db_id), table_names=tables)
        return build_prompt(GenerationInput(q.question_id, q.db_id, q.question, q.evidence), schema)

    def run(self, q: Question, condition: str, trace=None) -> dict:
        """`trace(step, data)`, if given, is told about each phase as it happens, for
        the dashboard's live view. It never changes the record. Without a gold query
        (a question typed in the dashboard) the answer is executed but not scored."""
        if condition not in CONDITIONS:
            raise ValueError(f"condition must be one of {CONDITIONS}")
        cfg, schema = self.config, self.schemas[q.db_id]
        emit = trace or (lambda step, data: None)

        emit("linking_start", {"model": cfg.linking_model, "tables": sorted(schema)})
        link = link_tables(q, schema, self.coordinator, cfg)
        emit("linking_done", {"tables": list(link.tables), "fallback": link.fallback_reason,
                              "max_path_length": link.max_path_length,
                              "n_columns": link.n_columns, **_call_info(link.call)})
        prompt = self.prompt(q, link.tables)
        if condition == "C":
            # The same request as D's first sample (cheap model, temperature 0), so C
            # reuses D's cached call: C is exactly "D with k=1 and no vote".
            k, k_reason = 1, "condition C: one cheap call"
            model = cfg.voting_pool[0]
            request = LLMRequest(model, prompt, cfg.first_temperature, cfg.max_tokens, sample_index=0)
            emit("k", {"k": k, "reason": k_reason, "samples": [_sample_info(request)],
                       "prompt_chars": len(prompt)})
            call = self.coordinator.call(request, "generation")
            emit("sample_done", {**_sample_info(request), "sql": sql_from(call.text), **_call_info(call)})
            generated = [(model, call)]
        else:
            k, k_reason = choose_k(link, cfg)
            pool = cfg.voting_pool
            emit("k", {"k": k, "reason": k_reason, "prompt_chars": len(prompt), "samples": [
                {"index": i, "model": pool[i % len(pool)],
                 "temperature": cfg.first_temperature if i < len(pool) else cfg.resample_temperature}
                for i in range(k)]})
            generated = self.coordinator.generate(prompt, k, on_done=lambda r, c: emit(
                "sample_done", {**_sample_info(r), "sql": sql_from(c.text), **_call_info(c)}))

        candidates = []
        for i, (model, call) in enumerate(generated):
            sql = sql_from(call.text)
            candidates.append(Candidate(i, model, cfg.models[model].family, sql,
                                        self.executor.execute(q.db_id, sql)))
            emit("executed", {"index": i, **_exec_info(candidates[-1].result)})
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
        groups: dict = {}
        for c in candidates:
            if c.result.ok:
                groups.setdefault(result_key(c.result), []).append(c.index)
        emit("vote", {"winner": vote.winner.index if vote.winner else None, "votes": vote.votes,
                      "n_candidates": vote.n_candidates, "n_valid": vote.n_valid,
                      "groups": list(groups.values()), "clear_majority": vote.clear_majority,
                      "reason": reason, "escalate": escalated})
        strong_sql = None
        if escalated:
            emit("escalation_start", {"model": cfg.strong_model})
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
            emit("escalation_done", {"model": cfg.strong_model, "sql": strong_sql,
                                     "used": sql == strong_sql, **_exec_info(strong),
                                     **_call_info(call)})

        if q.gold_sql:
            status, correct = self.executor.score(q, sql)
        else:
            status, correct = "no_reference", None
        emit("scored", {"status": status, "correct": correct, "sql": sql})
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
