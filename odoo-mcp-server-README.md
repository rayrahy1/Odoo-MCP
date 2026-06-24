# Odoo MCP Connector (remote)

Single-file, dependency-free Python HTTP server exposing Odoo as a remote
MCP server, for use with Claude's "Add custom connector" dialog.

## Deploy on Render (free)

1. Put these files in a new GitHub repo (web upload is fine, no git needed).
2. On Render.com: New -> Web Service -> connect that repo.
3. Render should auto-detect `render.yaml`. If asked manually:
   - Runtime: Python 3
   - Build command: (leave blank / `true`)
   - Start command: `python3 server.py`
4. In the service's Environment tab, set:
   - ODOO_URL, ODOO_DB, ODOO_USERNAME, ODOO_API_KEY (same as odoo_config.py)
   - AUTH_TOKEN: a long random string you make up (this is your connector password)
5. Deploy. Render gives you a URL like `https://odoo-mcp-connector-xxxx.onrender.com`.

## Connect it in Claude

In "Add custom connector":
- Name: Odoo
- Remote MCP server URL: `https://odoo-mcp-connector-xxxx.onrender.com/mcp?token=YOUR_AUTH_TOKEN`
- Leave OAuth fields blank.

Note: Render's free tier sleeps after 15 minutes idle; the first request
after that takes ~30-60s to wake up.
