import os
import uvicorn

if __name__ == "__main__":
    host = os.environ.get("JUDGMENT_HOST", "127.0.0.1")
    port = int(os.environ.get("JUDGMENT_PORT", "8000"))
    print(f"Judgment App starting on http://{host}:{port}")
    uvicorn.run("backend.main:app", host=host, port=port, reload=False)
