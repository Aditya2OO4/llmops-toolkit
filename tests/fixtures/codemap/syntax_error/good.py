from fastapi import FastAPI

app = FastAPI()


@app.get("/still-here")
def still_here():
    return {}
