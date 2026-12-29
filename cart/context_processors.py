def cart(request):
    """Number of items in the cart, read from the session (no database query)."""
    session = getattr(request, "session", None)
    return {"cart_count": sum(session.get("cart", {}).values()) if session is not None else 0}
