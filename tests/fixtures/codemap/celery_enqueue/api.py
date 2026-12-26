from fastapi import FastAPI

import tasks
from tasks import send_email

app = FastAPI()


@app.post("/signup")
def signup(email: str):
    send_email.delay(email)
    tasks.cleanup.apply_async()
    return {"ok": True}


def requeue(job):
    job.delay()  # job is unknown: counted as unresolved, never guessed
