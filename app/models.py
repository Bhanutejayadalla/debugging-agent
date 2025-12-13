from pydantic import BaseModel
from typing import List, Optional, Dict
class DebugResult(BaseModel):
    filename: str
    language: str
    original_code: str
    fixed_code: str
    bug_type: str
    severity: str
    root_cause: str
    fix_explanation: str
    # NEW: Store the step-by-step reasoning
    analysis_steps: List[str] 
    diff_html: Optional[str] = None
class RawDebugRequest(BaseModel):
    code: str
    language: str = "python"  # Default hint, but engine can auto-detect
    filename: str = "raw_input.py" # Virtual filename for logging
    error_context: Optional[str] = None
class ChatRequest(BaseModel):
    code_context: str
    user_message: str
    history: List[Dict[str, str]] = []

class ChatResponse(BaseModel):
    reply: str