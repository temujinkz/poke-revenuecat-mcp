#!/usr/bin/env python3
"""
poke-revenuecat-mcp

A FastMCP server that exposes RevenueCat's REST API to Poke so you can ask
"how is my app doing on RevenueCat?" from iMessage.

Auth model:
  - Poke -> this MCP:        x-api-key or Authorization: Bearer <POKE_API_KEY>
  - this MCP -> RevenueCat:  Authorization: Bearer <REVENUECAT_*_API_KEY>
"""

import os
import secrets
from typing import Any

import httpx
from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_request
from fastmcp.server.middleware.middleware import (
    Middleware,
    MiddlewareContext,
    CallNext,
)


load_dotenv()

# RevenueCat has two server-side API keys. Both are Bearer-auth.
#   V1 secret key (per app):     used for the legacy /v1/subscribers endpoints.
#   V2 secret key (per project): used for the project-scoped /v2 resources.
RC_V1_API_KEY = os.getenv("REVENUECAT_V1_API_KEY")
RC_V2_API_KEY = os.getenv("REVENUECAT_V2_API_KEY")
RC_PROJECT_ID = os.getenv("REVENUECAT_PROJECT_ID")

POKE_API_KEY = os.getenv("POKE_API_KEY")

if not POKE_API_KEY:
    raise RuntimeError(
        "POKE_API_KEY is required. Set it in your environment so this MCP "
        "rejects requests that aren't from Poke."
    )

V1_BASE = "https://api.revenuecat.com/v1"
V2_BASE = "https://api.revenuecat.com/v2"


class ApiKeyMiddleware(Middleware):
    """Reject any inbound request that doesn't carry our shared Poke key."""

    def __init__(self, api_key: str, header_name: str = "x-api-key"):
        self.api_key = api_key
        self.header_name = header_name

    async def on_message(self, context: MiddlewareContext, call_next: CallNext):
        request = get_http_request()
        provided = request.headers.get(self.header_name)

        if not provided:
            auth = request.headers.get("authorization")
            if auth and auth.lower().startswith("bearer "):
                provided = auth[7:].strip()

        if not provided or not secrets.compare_digest(provided, self.api_key):
            raise PermissionError("Missing or invalid API key.")

        return await call_next(context)


mcp = FastMCP("poke-revenuecat-mcp", middleware=[ApiKeyMiddleware(POKE_API_KEY)])


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def _get(url: str, key: str | None, params: dict | None = None) -> dict[str, Any]:
    if not key:
        return {
            "ok": False,
            "status": 0,
            "error": (
                "API key is not configured for this endpoint. Set "
                "REVENUECAT_V1_API_KEY or REVENUECAT_V2_API_KEY in .env."
            ),
            "url": url,
        }

    headers = {
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
    }

    try:
        r = httpx.get(url, headers=headers, params=params, timeout=60.0)
    except httpx.HTTPError as exc:
        return {"ok": False, "status": 0, "error": str(exc), "url": url}

    if r.status_code >= 400:
        return {
            "ok": False,
            "status": r.status_code,
            "error": r.text,
            "url": str(r.url),
        }

    try:
        data = r.json()
    except ValueError:
        return {"ok": True, "data": r.text, "url": str(r.url)}

    return {"ok": True, "data": data}


def rc_v1_get(path: str, params: dict | None = None) -> dict[str, Any]:
    return _get(V1_BASE + path, RC_V1_API_KEY, params)


def rc_v2_get(path: str, params: dict | None = None) -> dict[str, Any]:
    return _get(V2_BASE + path, RC_V2_API_KEY, params)


def _project() -> str:
    if not RC_PROJECT_ID:
        raise ValueError(
            "REVENUECAT_PROJECT_ID is not set. Find your project id in the "
            "RevenueCat dashboard URL: app.revenuecat.com/projects/<id>."
        )
    return RC_PROJECT_ID


def _summarize_subscriber(subscriber: dict[str, Any]) -> dict[str, Any]:
    """Boil a /v1/subscribers payload down to what's useful in chat."""
    subscriptions = subscriber.get("subscriptions") or {}
    entitlements = subscriber.get("entitlements") or {}

    active_entitlements = []
    for name, data in entitlements.items():
        active_entitlements.append({
            "entitlement": name,
            "product_identifier": data.get("product_identifier"),
            "expires_date": data.get("expires_date"),
            "purchase_date": data.get("purchase_date"),
            "grace_period_expires_date": data.get("grace_period_expires_date"),
        })

    active_subscriptions = []
    for product_id, data in subscriptions.items():
        active_subscriptions.append({
            "product_identifier": product_id,
            "store": data.get("store"),
            "period_type": data.get("period_type"),
            "purchase_date": data.get("purchase_date"),
            "expires_date": data.get("expires_date"),
            "is_sandbox": data.get("is_sandbox"),
            "unsubscribe_detected_at": data.get("unsubscribe_detected_at"),
            "billing_issues_detected_at": data.get("billing_issues_detected_at"),
            "auto_resume_date": data.get("auto_resume_date"),
        })

    return {
        "original_app_user_id": subscriber.get("original_app_user_id"),
        "first_seen": subscriber.get("first_seen"),
        "last_seen": subscriber.get("last_seen"),
        "original_purchase_date": subscriber.get("original_purchase_date"),
        "management_url": subscriber.get("management_url"),
        "active_entitlements": active_entitlements,
        "subscriptions": active_subscriptions,
        "non_subscription_purchases_count": len(
            subscriber.get("non_subscriptions") or {}
        ),
    }


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@mcp.tool(description="""
Use when the user asks: 'How is my app doing on RevenueCat?' 'Give me a RC overview' or 'What apps and products do I have?'
Returns a project-level snapshot: project metadata, configured apps, products, entitlements, and offerings.
This is the best 'first call' tool when the user wants a general status report.""")
def get_project_summary() -> dict[str, Any]:
    project_id = _project()

    apps = rc_v2_get(f"/projects/{project_id}/apps", {"limit": 50})
    products = rc_v2_get(f"/projects/{project_id}/products", {"limit": 50})
    entitlements = rc_v2_get(f"/projects/{project_id}/entitlements", {"limit": 50})
    offerings = rc_v2_get(f"/projects/{project_id}/offerings", {"limit": 50})

    return {
        "project_id": project_id,
        "apps": apps.get("data") if apps.get("ok") else apps,
        "products": products.get("data") if products.get("ok") else products,
        "entitlements": entitlements.get("data") if entitlements.get("ok") else entitlements,
        "offerings": offerings.get("data") if offerings.get("ok") else offerings,
    }


@mcp.tool(description="""
Use when the user asks: 'What apps do I have on RevenueCat?' or 'List my RevenueCat apps'.
Returns the apps configured under the current RevenueCat project (iOS, Android, web, Stripe, etc.).""")
def list_apps(limit: int = 50) -> dict[str, Any]:
    return rc_v2_get(f"/projects/{_project()}/apps", {"limit": limit})


@mcp.tool(description="""
Use when the user asks: 'What products do I have?' or 'List my RevenueCat products'.
Returns the products (store-side SKUs and their RC mappings) configured under the project.""")
def list_products(limit: int = 50) -> dict[str, Any]:
    return rc_v2_get(f"/projects/{_project()}/products", {"limit": limit})


@mcp.tool(description="""
Use when the user asks: 'What entitlements do I have?' 'Show my entitlements' or 'What do my paying users get?'
Entitlements are the canonical 'access levels' RC checks against (e.g. pro, lifetime). Returns each entitlement's id, display name, and attached products.""")
def list_entitlements(limit: int = 50) -> dict[str, Any]:
    return rc_v2_get(f"/projects/{_project()}/entitlements", {"limit": limit})


@mcp.tool(description="""
Use when the user asks: 'What offerings do I have?' 'Show my paywall offerings' or 'What packages am I selling?'
Offerings are paywall-level groupings (Default, Onboarding, etc.) of one or more packages. Returns offerings with their packages.""")
def list_offerings(limit: int = 50) -> dict[str, Any]:
    return rc_v2_get(f"/projects/{_project()}/offerings", {"limit": limit})


@mcp.tool(description="""
Use when the user asks about a SPECIFIC user by their app_user_id (or original_app_user_id).
Returns a focused summary of that subscriber's RevenueCat record: active subscriptions, active entitlements,
expiration dates, store, billing issues, and unsubscribe detection. Best for 'why is user X not paid anymore?' debugging.""")
def get_customer(app_user_id: str) -> dict[str, Any]:
    r = rc_v1_get(f"/subscribers/{app_user_id}")
    if not r["ok"]:
        return r

    subscriber = (r["data"] or {}).get("subscriber") or {}
    return {
        "ok": True,
        "subscriber": _summarize_subscriber(subscriber),
    }


@mcp.tool(description="""
Use when the user asks: 'Show my recent customers' 'Who signed up recently?' or 'List the latest RevenueCat users'.
Returns the most recent customers under the project. RC paginates with cursors; pass `starting_after` from the
previous response's pagination metadata to walk further back.""")
def list_recent_customers(
    limit: int = 25,
    starting_after: str | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {"limit": min(max(limit, 1), 100)}
    if starting_after:
        params["starting_after"] = starting_after

    return rc_v2_get(f"/projects/{_project()}/customers", params)


@mcp.tool(description="""
Use ONLY when the user asks for the current RevenueCat project id this MCP is wired to.
Returns the configured project id. Useful for confirming which project is being inspected before
a destructive-sounding question. Read-only.""")
def get_configured_project() -> dict[str, Any]:
    return {"project_id": _project()}


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
