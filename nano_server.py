from mcp.server.mcpserver import MCPServer

mcp = MCPServer("ekiben-mcp")

@mcp.tool()
def add(a:int, b:int) -> int:
    """2つの整数a,bを足した値を返す"""
    return a + b


if __name__ == "__main__":
    mcp.run(transport="stdio")
