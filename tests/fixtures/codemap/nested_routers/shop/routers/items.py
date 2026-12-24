from fastapi import APIRouter

router = APIRouter(prefix="/items")


@router.get("/{item_id}")
def get_item(item_id: int):
    """Look up one item. Uses key sk-abcdefghijklmnopqrstuvwxyz0123456789 for the lookup.

    SECOND_DOC_LINE_SENTINEL: only the first line of a docstring may ever be returned.
    """
    body_secret = "FUNCTION_BODY_SENTINEL"
    return {"id": item_id, "note": body_secret}


@router.api_route("/{item_id}", methods=["PUT", "PATCH"])
def change_item(item_id: int):
    return {"id": item_id}
