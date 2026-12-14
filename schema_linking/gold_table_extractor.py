
import sqlglot
from sqlglot import exp


def extract_gold_tables(sql):
    """
    Extract actual database table names from Gold SQL.
    Supports JOINs, subqueries, and CTEs.
    """

    if not isinstance(sql, str) or not sql.strip():
        return []

    parsed = sqlglot.parse_one(sql, read="sqlite")

    if parsed is None:
        return []

    # Collect CTE names so they are not mistaken for database tables
    cte_names = {
        cte.alias_or_name.lower()
        for cte in parsed.find_all(exp.CTE)
    }

    tables = set()

    for table in parsed.find_all(exp.Table):
        table_name = table.name

        if table_name and table_name.lower() not in cte_names:
            tables.add(table_name)

    return sorted(tables)
