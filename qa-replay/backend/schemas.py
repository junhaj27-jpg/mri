from typing import Literal
from pydantic import BaseModel


class RunInput(BaseModel):
    target: Literal['v1', 'v2', 'v3']
    original_run_id: int | None = None
    requirement_version_id: int | None = None
