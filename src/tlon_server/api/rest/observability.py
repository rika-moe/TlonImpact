from aiohttp import web

from .common import RestHandlerBase, _parse_limit


class ObservabilityHandlers(RestHandlerBase):

    async def handle_list_traces(self, request: web.Request) -> web.Response:
        if not self.observability:
            return self._json_response(
                {"status": "error", "message": "Trace store not available"}, status=503
            )

        try:
            limit = int(request.query.get("limit", 100))
            limit = min(limit, 1000)
        except ValueError:
            limit = 100

        source = request.query.get("source")

        traces = await self.observability.list_traces(limit=limit, source=source)

        return self._json_response(
            {
                "traces": [trace.to_dict() for trace in traces],
                "count": len(traces),
            }
        )

    async def handle_get_trace(self, request: web.Request) -> web.Response:
        if not self.observability:
            return self._json_response(
                {"status": "error", "message": "Trace store not available"}, status=503
            )

        trace_id = request.match_info["trace_id"]
        trace = await self.observability.get_trace(trace_id)

        if not trace:
            return self._json_response({"error": f"Trace '{trace_id}' not found"}, status=404)

        return self._json_response(
            {
                "trace": trace.to_dict(),
                "span_tree": trace.get_span_tree(),
            }
        )

    async def handle_metrics(self, request: web.Request) -> web.Response:
        if not self.observability:
            return self._json_response(
                {"status": "error", "message": "Metrics service not available"}, status=503
            )

        return self._json_response(self.observability.metrics_snapshot())

    async def handle_get_agent_logs(self, request: web.Request) -> web.Response:
        agent_id = request.match_info["agent_id"]

        if self.members is None or self.members.get_config(agent_id) is None:
            return self._json_response({"error": f"Agent '{agent_id}' not found"}, status=404)

        if not self.observability:
            return self._json_response(
                {"status": "error", "message": "Log storage not available"}, status=503
            )

        logs = self.observability.read_logs(
            agent_id=agent_id,
            before=request.query.get("before"),
            limit=_parse_limit(request),
        )

        return self._json_response(
            {
                "agent_id": agent_id,
                "logs": logs,
                "count": len(logs),
            }
        )

    async def handle_list_logs(self, request: web.Request) -> web.Response:
        if not self.observability:
            return self._json_response(
                {"status": "error", "message": "Log storage not available"}, status=503
            )

        logs = self.observability.read_logs(
            agent_id=request.query.get("agent_id"),
            trace_id=request.query.get("trace_id"),
            level=request.query.get("level"),
            before=request.query.get("before"),
            limit=_parse_limit(request),
        )

        return self._json_response(
            {
                "logs": logs,
                "count": len(logs),
            }
        )
