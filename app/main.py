from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from typing import Optional
from .core import DebugEngine
from .models import DebugResult, ChatRequest, ChatResponse, RawDebugRequest

app = FastAPI(title="Debug Agent API")
engine = DebugEngine()

@app.post("/debug", response_model=DebugResult)
async def debug_code(
    file: UploadFile = File(...),
    error_context: Optional[str] = Form(None)
):
    try:
        content = await file.read()
        return engine.process(file.filename, content.decode("utf-8"), error_context)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
@app.post("/debug/raw", response_model=DebugResult)
async def debug_raw_code(request: RawDebugRequest):
    try:
        # We pass the raw code and the virtual filename to the engine
        return engine.process(
            filename=request.filename, 
            code=request.code, 
            error_context=request.error_context
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
# NEW ENDPOINT
@app.post("/chat", response_model=ChatResponse)
async def chat_about_code(request: ChatRequest):
    try:
        return engine.chat(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))