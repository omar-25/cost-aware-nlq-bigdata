
import sqlite3
from pathlib import Path
import sys

# Make project root accessible
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from schema_linking.schema_extractor import extract_schema

# Create a temporary test database
db_path = PROJECT_ROOT / "data" / "test.db"

connection = sqlite3.connect(db_path)
cursor = connection.cursor()

cursor.execute("""
CREATE TABLE Customers (
    customer_id INTEGER PRIMARY KEY,
    customer_name TEXT
)
""")

cursor.execute("""
CREATE TABLE Orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER,
    amount REAL,
    FOREIGN KEY (customer_id)
    REFERENCES Customers(customer_id)
)
""")

connection.commit()
connection.close()

# Test extraction
schema = extract_schema(db_path)

print("Extracted Schema:")
for table, details in schema.items():
    print(f"\nTable: {table}")
    print("Columns:", details["columns"])
    print("Foreign Keys:", details["foreign_keys"])
