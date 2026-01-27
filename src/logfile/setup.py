# src/logfile/setup.py

import csv
from pathlib import Path
from datetime import datetime

LOG_DIR = Path("logs")

CSV_HEADER = [
    "timestamp",
    "event",
    "step",
    "measured",
    "expected",
    "tolerance",
    "units",
    "result",
    "message",
]


class TestLogger:
    def __init__(self, serial_number: str):
        LOG_DIR.mkdir(exist_ok=True)

        self.filepath = LOG_DIR / f"{serial_number}.csv"
        self.file = open(self.filepath, mode="a", newline="", encoding="utf-8")
        self.writer = csv.writer(self.file)

        # Write header only if file is new
        if self.file.tell() == 0:
            self.writer.writerow(CSV_HEADER)
            self.file.flush()

    def log(self, *,
            event="INFO",
            step="",
            measured="",
            expected="",
            tolerance="",
            units="",
            result="",
            message=""):

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        self.writer.writerow([
            timestamp,
            event,
            step,
            measured,
            expected,
            tolerance,
            units,
            result,
            message
        ])
        self.file.flush()  # 🔑 ensures immediate disk write

    def close(self):
        self.file.close()
