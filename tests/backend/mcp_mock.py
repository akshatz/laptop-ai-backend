"""A stand-in for the market-data MCP server: answers the protocol's own requests and passes each
tool call to the test's handler."""
import json

import httpx


def transport(on_tool_call):
    def handler(request):
        message = json.loads(request.content)
        if "id" not in message:  # a notification
            return httpx.Response(202)
        method = message["method"]
        if method == "initialize":
            result = {"protocolVersion": message["params"]["protocolVersion"], "capabilities": {"tools": {}},
                      "serverInfo": {"name": "market-data", "version": "1"}}
        elif method == "tools/list":
            result = {"tools": []}
        else:
            reply = on_tool_call(request)
            if reply.status_code != 200:
                return reply
            data = next(line[5:] for line in reply.text.splitlines() if line.startswith("data:"))
            result = json.loads(data)["result"]
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": message["id"], "result": result})

    return httpx.MockTransport(handler)
