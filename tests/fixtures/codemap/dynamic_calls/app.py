from fastapi import FastAPI

app = FastAPI()


def helper_a():
    return "a"


def helper_b():
    return "b"


HANDLERS = {"a": helper_a, "b": helper_b}


@app.get("/dispatch/{name}")
def dispatch(name: str):
    first = HANDLERS[name]()  # a subscript: unresolved
    second = getattr(__import__("os"), "getcwd")()  # the result of a call: unresolved
    return run(lambda: name, first, second)


def run(callback, *rest):
    return callback()  # a parameter: unresolved
