
import sqlite3


def extract_schema(db_path):
    """Extract tables, columns, primary keys and foreign keys."""

    connection = sqlite3.connect(db_path)
    cursor = connection.cursor()

    schema = {}

    cursor.execute("""
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
        AND name NOT LIKE 'sqlite_%'
    """)

    tables = cursor.fetchall()

    for (table_name,) in tables:

        cursor.execute(
            f'PRAGMA table_info("{table_name}")'
        )
        columns = cursor.fetchall()

        cursor.execute(
            f'PRAGMA foreign_key_list("{table_name}")'
        )
        foreign_keys = cursor.fetchall()

        schema[table_name] = {
            "columns": [
                {
                    "name": col[1],
                    "type": col[2],
                    "primary_key": bool(col[5])
                }
                for col in columns
            ],
            "foreign_keys": [
                {
                    "referenced_table": fk[2],
                    "from_column": fk[3],
                    "to_column": fk[4]
                }
                for fk in foreign_keys
            ]
        }

    connection.close()
    return schema
