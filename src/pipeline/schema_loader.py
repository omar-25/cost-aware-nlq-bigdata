"""Read SQLite table metadata for prompts and downstream schema selection."""

from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from itertools import groupby
import sqlite3

from .contracts import DatabasePath
from .sql_executor import _connect_read_only


@dataclass(frozen=True)
class ColumnSchema:
    """Declared column type and one-based position in the primary key, if any."""

    name: str
    data_type: str
    primary_key_position: int


@dataclass(frozen=True)
class ForeignKey:
    """A foreign key with local and referenced columns in matching order."""

    columns: tuple[str, ...]
    referenced_table: str
    referenced_columns: tuple[str | None, ...]


@dataclass(frozen=True)
class TableSchema:
    """Column and key metadata for one table."""

    columns: tuple[ColumnSchema, ...]
    foreign_keys: tuple[ForeignKey, ...]

    @property
    def primary_key(self) -> tuple[str, ...]:
        """Primary-key columns in key order, including composite keys."""
        key_columns = (column for column in self.columns if column.primary_key_position)
        return tuple(
            column.name
            for column in sorted(key_columns, key=lambda column: column.primary_key_position)
        )


def _quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _load_table(conn: sqlite3.Connection, name: str) -> TableSchema:
    quoted = _quote_identifier(name)
    columns = tuple(
        ColumnSchema(column_name, data_type, pk_position)
        for _, column_name, data_type, _, _, pk_position, _ in conn.execute(
            f"PRAGMA main.table_xinfo({quoted})"
        )
    )

    foreign_keys = []
    foreign_key_rows = sorted(conn.execute(f"PRAGMA main.foreign_key_list({quoted})"))
    for _, rows in groupby(foreign_key_rows, key=lambda row: row[0]):
        entries = list(rows)
        foreign_keys.append(
            ForeignKey(
                columns=tuple(row[3] for row in entries),
                referenced_table=entries[0][2],
                referenced_columns=tuple(row[4] for row in entries),
            )
        )
    return TableSchema(columns=columns, foreign_keys=tuple(foreign_keys))


def load_schema(
    database_path: DatabasePath, *, table_names: Iterable[str] | None = None
) -> dict[str, TableSchema]:
    """Load all user tables or an explicit subset, keyed by table name.

    Table names in a subset must match their declared names. An empty subset
    yields an empty schema. References to omitted tables remain in the metadata.
    Unknown table names raise ValueError. Database errors propagate to the caller.
    """
    with closing(_connect_read_only(database_path)) as conn:
        available = [
            name
            for (name,) in conn.execute(
                "SELECT name FROM main.sqlite_schema "
                "WHERE type = 'table' AND name NOT GLOB 'sqlite_*' ORDER BY name"
            )
        ]
        if table_names is not None:
            if isinstance(table_names, str):
                raise TypeError("table_names must be a collection of table names")
            selected = set(table_names)
            unknown = selected.difference(available)
            if unknown:
                raise ValueError(f"Unknown tables: {', '.join(sorted(unknown))}")
            available = [name for name in available if name in selected]

        return {name: _load_table(conn, name) for name in available}
