import os
from contextlib import contextmanager
from mysql.connector import Error, pooling
from dotenv import load_dotenv

load_dotenv()


class DatabaseConnectionError(Exception):
    """Raised when connecting to or pooling MySQL fails."""


class TransformationError(Exception):
    """Raised when data cleansing or key mapping fails."""


class DatabaseManager:
    def __init__(self, database: str, pool_size: int = 5):
        self._host = os.getenv("DB_HOST", "127.0.0.1")
        self._port = int(os.getenv("DB_PORT", "3306"))
        self._user = os.getenv("DB_USER", "root")
        self._password = os.getenv("DB_PASSWORD", "")
        self._database = database
        self._pool = self._create_pool(pool_size)

    def _create_pool(self, pool_size: int) -> pooling.MySQLConnectionPool:
        try:
            return pooling.MySQLConnectionPool(
                pool_name=f"pool_{self._database}",
                pool_size=pool_size,
                host=self._host,
                port=self._port,
                user=self._user,
                password=self._password,
                database=self._database,
                autocommit=False,
            )
        except Error as exc:
            raise DatabaseConnectionError(f"Pool init failed for {self._database}: {exc}") from exc

    @contextmanager
    def get_cursor(self, dictionary: bool = False):
        conn = None
        cursor = None
        try:
            conn = self._pool.get_connection()
            cursor = conn.cursor(dictionary=dictionary)
            yield cursor
            conn.commit()
        except Error as exc:
            if conn:
                conn.rollback()
            raise DatabaseConnectionError(f"DB operation failed on {self._database}: {exc}") from exc
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()