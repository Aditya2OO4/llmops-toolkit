from fastapi import FastAPI

import helpers

app = FastAPI()


@app.post("/ask")
def ask(question: str):
    return {"answer": helpers.answer(question), "page": helpers.fetch_page()}
