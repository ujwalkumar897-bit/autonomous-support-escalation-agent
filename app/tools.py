from pydantic import BaseModel, Field

class LookupOrderArgs(BaseModel):
    order_id: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9-]+$")

class ToolRegistry:
    """Explicit allow-list; never evaluates arbitrary names or code."""
    def __init__(self):
        self._tools = {"lookup_order": (LookupOrderArgs, self._lookup_order)}
    def invoke(self, name: str, arguments: dict):
        if name not in self._tools:
            raise ValueError("Tool is not allow-listed")
        schema, handler = self._tools[name]
        parsed = schema.model_validate(arguments)
        return handler(parsed)
    @staticmethod
    def _lookup_order(args: LookupOrderArgs):
        return {"order_id": args.order_id, "status": "demo_only", "source": "mock"}
