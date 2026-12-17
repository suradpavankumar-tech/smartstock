from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, List, Any
from datetime import datetime

MAX_SYNC_BATCH_ITEMS = 100


class OfflineQueueItem(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    client_uuid: str = Field(..., min_length=1, max_length=120)
    action_type: str  # CREATE_INVOICE, RECORD_EXPENSE, STOCK_CHECK
    payload: dict
    created_at_client: datetime

class SyncPushRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    items: List[OfflineQueueItem] = Field(..., max_length=MAX_SYNC_BATCH_ITEMS)

class SyncItemResult(BaseModel):
    client_uuid: str
    status: str  # PROCESSED, CONFLICT, DUPLICATE_SKIPPED, FAILED
    server_id: Optional[str] = None
    message: str

class SyncPushResponse(BaseModel):
    processed_count: int
    skipped_count: int
    failed_count: int
    results: List[SyncItemResult]

class SyncStatusResponse(BaseModel):
    server_time: datetime
    active_business_id: int
    business_name: str
    pending_conflicts_count: int
    connection_status: str = "ONLINE"
