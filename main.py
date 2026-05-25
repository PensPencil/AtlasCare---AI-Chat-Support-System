from fastapi import FastAPI
from pydantic import BaseModel
import uvicorn
from agent import run_agent
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class QueryRequest(BaseModel):
    message: str
    session_id: str
    customer_id: str = "CUST-001"

@app.get("/health")
def health():
    return {"HTTP 200"}

@app.post("/query")
async def query(request: QueryRequest):
    if not request.message.strip():
        return {
            "response": "Please enter a message.",
            "trace": {
                "trace_id": None,
                "session_id": request.session_id,
                "latency_ms": 0,
                "tool_calls": []
            }
        }
    if not request.session_id.strip():
        return {
            "response": "A session_id is required.",
            "trace": {
                "trace_id": None,
                "session_id": None,
                "latency_ms": 0,
                "tool_calls": []
            }
        }
    try:
        return run_agent(request.message, request.session_id, request.customer_id)
    except Exception as e:
        print(f"[ERROR] run_agent failed: {e}")
        error_str = str(e)
        if "429" in error_str or "rate_limit" in error_str.lower():
            user_message = "I'm temporarily unavailable due to high demand. Please try again in a few minutes."
        else:
            user_message = "Something went wrong on our end. Please try again."
        return {
            "response": user_message,
            "trace": {
                "trace_id": None,
                "session_id": request.session_id,
                "latency_ms": 0,
                "tool_calls": []
            }
        }

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)