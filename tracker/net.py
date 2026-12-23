"""The app has its own version of this (it draws every call on a map). Here it's a plain httpx client."""
import httpx


def client(**kwargs):
    return httpx.AsyncClient(**kwargs)
