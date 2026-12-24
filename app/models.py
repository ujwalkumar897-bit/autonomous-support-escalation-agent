from pydantic import BaseModel, Field
from typing import Literal

class Ticket(BaseModel):
    ticket_id: str = Field(min_length=1, max_length=80)
    subject: str = Field(min_length=1, max_length=240)
    message: str = Field(min_length=1, max_length=10000)
    customer_tier: Literal["standard", "premium", "enterprise"] = "standard"
