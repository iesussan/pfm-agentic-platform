"""Storage adapter implementations.

Import the abstract base and all concrete backends from here:

    from framework.history_provider.adapters import (
        StorageAdapter,
        FileStorageAdapter,
        PostgresStorageAdapter,
        RedisStorageAdapter,
    )
"""

from framework.history_provider.adapters.cosmos_storage_adapter import CosmosStorageAdapter
from framework.history_provider.adapters.file_storage_adapter import FileStorageAdapter
from framework.history_provider.adapters.postgres_storage_adapter import PostgresStorageAdapter
from framework.history_provider.adapters.redis_storage_adapter import RedisStorageAdapter
from framework.history_provider.adapters.storage_adapter import StorageAdapter

__all__ = [
    "StorageAdapter",
    "FileStorageAdapter",
    "PostgresStorageAdapter",
    "RedisStorageAdapter",
    "CosmosStorageAdapter",
]
