import os
import sqlite3
from datetime import datetime
from typing import Optional


class ScraperLogger:
    def __init__(self, db_path: str = "data/log/scraper_logs.db", branch: str = "main", month: str = None):
        self.db_path = db_path
        self.branch = branch
        self.month = month or datetime.now().strftime("%Y-%m")

        os.makedirs(os.path.dirname(db_path) if os.path.dirname(db_path) else ".", exist_ok=True)

        self._init_database()

    def _init_database(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS execution_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                level TEXT NOT NULL,
                url TEXT,
                message TEXT NOT NULL,
                branch TEXT NOT NULL,
                month TEXT NOT NULL,
                status_code INTEGER,
                error_type TEXT
            )
        """
        )

        conn.commit()
        conn.close()

    def log(
        self,
        level: str,
        message: str,
        url: Optional[str] = None,
        status_code: Optional[int] = None,
        error_type: Optional[str] = None,
    ):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute(
            """
            INSERT INTO execution_logs
            (timestamp, level, url, message, branch, month, status_code, error_type)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (timestamp, level, url, message, self.branch, self.month, status_code, error_type),
        )

        conn.commit()
        conn.close()

    def log_start(self, url: str = None):
        self.log("INFO", "Scraping run started", url=url)
        print(f"Scraping dimulai untuk URL: {url}" if url else "Scraping dimulai.")

    def log_end(self, url: str = None, success: bool = True):
        status = "completed successfully" if success else "completed with errors"
        self.log("INFO", f"Scraping run {status}", url=url)
        print(
            f"Scraping selesai untuk URL: {url} dengan status: {status}"
            if url
            else f"Scraping selesai dengan status: {status}."
        )

    def log_info(self, message: str, url: str = None):
        self.log("INFO", message, url=url)
        print(f"INFO: {message}")

    def log_debug(self, message: str, url: str = None):
        self.log("DEBUG", message, url=url)
        print(f"DEBUG: {message}")

    def log_warning(self, message: str, url: str = None):
        self.log("WARN", message, url=url)
        print(f"WARNING: {message}")

    def log_error(self, message: str, url: str = None, status_code: int = None, error_type: str = None):
        self.log("ERROR", message, url=url, status_code=status_code, error_type=error_type)
        print(f"ERROR: {message}")

    def log_failed_request(self, url: str, status_code: int = None, error_message: str = None):
        message = f"Failed request: {error_message}" if error_message else "Request failed"
        self.log_error(message, url=url, status_code=status_code, error_type="HTTP_ERROR")
        print(f"FAILED REQUEST: {message} for URL: {url} with status code: {status_code}")
