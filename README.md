# RevenueCat MCP for Poke

Custom MCP server that exposes RevenueCat's REST API to [Poke](https://poke.com) so you can ask "how is my app doing on RevenueCat?" from iMessage. Built for indie iOS founders who already live in Poke and don't want to keep opening the dashboard.

> Inspired by [iamhenry/revenuecat-mcp](https://github.com/iamhenry/revenuecat-mcp), written from scratch for the Poke conversational use case (Bearer / x-api-key middleware, deploy-on-Render config, V1 + V2 RevenueCat API coverage, summarized customer responses).

## What this is

- **Read‑only.** No writes to your RC project.
- **Poke‑authenticated.** Inbound calls must carry a shared secret you set in Poke's connection settings.
- **FastMCP over Streamable HTTP**, same shape as my [`poke-canvas-mcp`](https://github.com/temujinkz/poke-canvas-mcp) fork.

## What you can ask Poke

- "How is my RevenueCat project looking?"
- "List my products / entitlements / offerings."
- "Show me my recent customers."
- "What's the subscription status for app_user_id `abc123`?"
- "Is anyone in a billing‑issues state?"

## Tools

| Tool | Use it for |
|---|---|
| `get_project_summary` | First‑call snapshot: apps, products, entitlements, offerings in one response |
| `list_apps` | Apps under the project (iOS, Android, web, Stripe, etc.) |
| `list_products` | Configured store SKUs and their RC mappings |
| `list_entitlements` | Access levels (e.g. `pro`, `lifetime`) and their attached products |
| `list_offerings` | Paywall offerings and their packages |
| `list_recent_customers` | Most‑recent customers, cursor‑paginated |
| `get_customer` | Focused summary of a single subscriber: active subs, entitlements, billing issues, unsubscribe detection |
| `get_configured_project` | Confirms which project this server is wired to |

`get_customer` returns a normalized shape (active subscriptions, active entitlements, billing flags, sandbox flag, management URL) instead of the raw `/v1/subscribers/{id}` blob, so Poke can quote it cleanly back over text.

## Setup

### 1. RevenueCat keys

You need **two** secret keys plus your project id:

| Var | Where to find it |
|---|---|
| `REVENUECAT_V1_API_KEY` | Per‑app secret. `app.revenuecat.com/projects/<project_id>/apps/<app_id>/api-keys` |
| `REVENUECAT_V2_API_KEY` | Per‑project secret. `app.revenuecat.com/projects/<project_id>/api-keys` |
| `REVENUECAT_PROJECT_ID` | The UUID in the project URL |

The V1 key powers `get_customer` (legacy `/v1/subscribers` endpoint, still the cleanest single‑user lookup). The V2 key powers everything project‑scoped.

### 2. Poke shared secret

Generate a strong random string (32+ characters) and put it in `POKE_API_KEY`. You'll set the same value in Poke's connection settings.

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 3. Run locally

```bash
git clone https://github.com/temujinkz/poke-revenuecat-mcp
cd poke-revenuecat-mcp

python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Fill in the four values from steps 1 and 2

python src/server.py
# In another terminal:
npx @modelcontextprotocol/inspector
```

The server runs at `http://localhost:8000/mcp`. Connect using the **Streamable HTTP** transport.

## Deploy on Render

`render.yaml` is included for one‑click deploy:

1. Fork this repo
2. Render -> New -> Blueprint -> connect the fork
3. Set the four env vars in the Render dashboard
4. Deploy

## Wire it into Poke

1. Go to [poke.com/settings/connections](https://poke.com/settings/connections)
2. Add a new MCP connection
3. URL: `https://<your-render-service>.onrender.com/mcp`
4. Header: `x-api-key: <your POKE_API_KEY>` (or `Authorization: Bearer <key>`)
5. Save

Quick test prompts:

- "Use the revenuecat connection's `get_project_summary` tool."
- "Look up the RevenueCat customer with app_user_id `<your_id>`."

## Why I built this

I run [Articulate AI](https://articulateai.com), an iOS coach for speech and communication. I check RevenueCat constantly, and I already use Poke for daily ops. Every glance at the RC dashboard from my phone is a context switch I'd rather not make. This makes RC a Poke conversation instead.

## Caveats and roadmap

- **No aggregate metrics yet (MRR, ARR, churn).** Those numbers live behind RevenueCat's Charts API which isn't part of the public V1 / V2 surface. Implementing them by walking customers and summing per‑product MRR works for small projects but not at scale, so I'm leaving it for a follow‑up.
- **Read‑only on purpose.** Granting / revoking entitlements, refunds, and customer mutations are intentionally out of scope. Poke‑driven mutation of billing state is a footgun.
- **Per‑project.** The server is wired to a single project at a time via `REVENUECAT_PROJECT_ID`. Run separate instances per project if you have more than one.

## License

MIT. See `LICENSE`.
