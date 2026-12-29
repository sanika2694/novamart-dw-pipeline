
from __future__ import annotations

import os
import re
from contextlib import contextmanager
from typing import Iterator

import mysql.connector
from mysql.connector import Error

from etl.exceptions import DatabaseConnectionError


class DatabaseManager:
    """
    Manages MySQL database connections and transactions
    for NovaMart OLTP and Data Warehouse databases.
    """

    def __init__(self, database: str):
        if not database or not re.fullmatch(r"[A-Za-z0-9_]+", database):
            raise ValueError("Invalid database name")

        self.database = database
        self.host = os.getenv("DB_HOST", "127.0.0.1")
        self.port = int(os.getenv("DB_PORT", "3306"))
        self.user = os.getenv("DB_USER", "root")
        self.password = os.getenv("DB_PASSWORD", "")

    def get_connection(self):
        """Create and return a new MySQL connection."""

        try:
            connection = mysql.connector.connect(
                host=self.host,
                port=self.port,
                user=self.user,
                password=self.password,
                database=self.database,
                connection_timeout=10,
                autocommit=False,
            )

            if not connection.is_connected():
                raise DatabaseConnectionError(
                    f"Could not connect to {self.database}",
                    stage="connection",
                )

            return connection

        except Error as exc:
            raise DatabaseConnectionError(
                f"MySQL connection failed for {self.database}: {exc}",
                stage="connection",
            ) from exc

    @contextmanager
    def get_cursor(self, dictionary: bool = False) -> Iterator:
        """
        Open a connection and cursor.
        Automatically commits successful operations and
        rolls back failed operations.
        """

        connection = None
        cursor = None

        try:
            connection = self.get_connection()
            cursor = connection.cursor(dictionary=dictionary)

            yield cursor

            connection.commit()

        except Exception as exc:
            if connection is not None:
                try:
                    connection.rollback()
                except Error:
                    pass

            if isinstance(exc, DatabaseConnectionError):
                raise

            raise DatabaseConnectionError(
                f"Database operation failed on {self.database}: {exc}",
                stage="cursor",
            ) from exc

        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except Error:
                    pass

            if connection is not None:
                try:
                    connection.close()
                except Error:
                    pass

    @contextmanager
    def transaction(self) -> Iterator:
        """
        Provide transaction management.
        Commit if successful; rollback if any operation fails.
        """

        connection = None

        try:
            connection = self.get_connection()

            yield connection

            connection.commit()

        except Exception as exc:
            if connection is not None:
                try:
                    connection.rollback()
                except Error:
                    pass

            if isinstance(exc, DatabaseConnectionError):
                raise

            raise DatabaseConnectionError(
                f"Transaction failed and rolled back "
                f"for {self.database}: {exc}",
                stage="transaction",
            ) from exc

        finally:
            if connection is not None:
                try:
                    connection.close()
                except Error:
                    pass

    def test_connection(self) -> bool:
        """Check whether the configured database is accessible."""

        with self.get_cursor(dictionary=True) as cursor:
            cursor.execute("SELECT DATABASE() AS database_name")
            result = cursor.fetchone()

            return bool(
                result and result["database_name"] == self.database
            )
