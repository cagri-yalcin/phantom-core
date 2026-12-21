"""Ingest adapters and the validating collector."""

from phantom_core.ingest.collector import DataCollector
from phantom_core.ingest.readers import CsvEventSource, JsonEventSource, source_for

__all__ = ["CsvEventSource", "DataCollector", "JsonEventSource", "source_for"]
