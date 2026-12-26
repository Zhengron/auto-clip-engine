from pydantic import BaseModel
from typing import Optional, List


class SOPRuleItem(BaseModel):
    id: Optional[int] = None
    category: str
    rule_key: str
    rule_value: str
    enforcement: str = "flexible"
    description: Optional[str] = None


class SOPUpdateRequest(BaseModel):
    rules: List[SOPRuleItem]
