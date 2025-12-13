from typing import Dict, Any
from datetime import datetime

OPERATIONS: Dict[str, Any] = {}
CODE_TO_UUID: Dict[str, str] = {}

def save_operation(uuid_op: str, payload: dict) -> None:
    OPERATIONS[uuid_op] = {
        "uuid_operation": uuid_op,
        "payload": payload,
        "created_at": datetime.utcnow().isoformat() + "Z",
    }
    CODE_TO_UUID[payload.get("code")] = uuid_op
