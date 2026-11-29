"""Checkpoint store lifecycle; domain records remain independently authoritative."""
import os
from contextlib import contextmanager
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from .db import DATABASE_URL

def postgres_dsn():
    return DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)

@contextmanager
def checkpoint_store():
    if DATABASE_URL.startswith("postgresql"):
        with PostgresSaver.from_conn_string(postgres_dsn()) as saver:
            saver.conn.execute("SET search_path TO langgraph")
            yield saver
    else:
        path = os.getenv("CHECKPOINT_SQLITE_PATH", "./langgraph-checkpoints.db")
        with SqliteSaver.from_conn_string(path) as saver:
            yield saver

def initialize_postgres():
    if not DATABASE_URL.startswith("postgresql"):
        return
    with PostgresSaver.from_conn_string(postgres_dsn()) as saver:
        saver.conn.execute("CREATE SCHEMA IF NOT EXISTS langgraph")
        saver.conn.execute("SET search_path TO langgraph")
        saver.setup()

if __name__ == "__main__": initialize_postgres()
