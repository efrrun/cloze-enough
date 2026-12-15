"""Outgoing HTTP requests that work both in normal Python and on Cloudflare Workers.

On Workers there are no sockets, so httpx's async client fails with
NotImplementedError; requests there go through the runtime's fetch() instead
(pyodide.http.pyfetch). Everywhere else they go through httpx.
"""
import asyncio
from typing import Mapping

import stripe

try:
    from pyodide.http import pyfetch
except ImportError:  # normal Python
    pyfetch = None


async def request(method: str, url: str, headers: Mapping[str, str], body=None,
                  timeout: float = 30) -> tuple[bytes, int, dict]:
    """Send a request; return (body, status code, headers)."""
    if pyfetch is not None:
        kwargs = {"method": method, "headers": dict(headers)}
        if body is not None:
            kwargs["body"] = body.decode() if isinstance(body, bytes) else body
        resp = await asyncio.wait_for(pyfetch(url, **kwargs), timeout)
        return await resp.bytes(), resp.status, dict(resp.headers)
    import httpx

    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.request(method, url, headers=headers, content=body)
    return resp.content, resp.status_code, dict(resp.headers)


class StripeFetchClient(stripe.HTTPClient):
    """Stripe's async calls, sent through request() above."""

    name = "fetch"

    async def request_async(self, method, url, headers, post_data=None):
        try:
            return await request(method.upper(), url, headers, post_data, timeout=80)
        except Exception as e:  # network failure: let Stripe's retry logic handle it
            raise stripe.APIConnectionError(
                f"Network error talking to Stripe ({type(e).__name__})", should_retry=True
            ) from e

    async def request_stream_async(self, method, url, headers, post_data=None):
        content, status, resp_headers = await self.request_async(method, url, headers, post_data)

        async def chunks():
            yield content

        return chunks(), status, resp_headers

    async def close_async(self):
        pass

    def sleep_async(self, secs):
        return asyncio.sleep(secs)

    def request(self, method, url, headers, post_data=None):
        raise RuntimeError("Use Stripe's *_async methods; synchronous calls aren't supported here.")
