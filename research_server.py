import os

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

# Dedicated MCP server for scientific research tools.
# Set RESEARCH_MCP_HOST in Render to the service hostname, without https://.
host = os.environ.get("RESEARCH_MCP_HOST", "").strip()

mcp = FastMCP(
    "Scientific Research Assistant",
    streamable_http_path="/sse",
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[host, f"{host}:*"] if host else [],
        allowed_origins=[f"https://{host}"] if host else [],
    ),
)

from research_workspace import register_research_workspace_tools

register_research_workspace_tools(mcp)

from pubmed_search import register_pubmed_tools

register_pubmed_tools(mcp)

from research_data_audit import register_data_audit_tools

register_data_audit_tools(mcp)

from research_evidence_audit import register_evidence_audit_tools

register_evidence_audit_tools(mcp)

from research_claim_verification import register_claim_verification_tools

register_claim_verification_tools(mcp)

app = mcp.streamable_http_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
