from app.auth import db
from app.knowledge import KnowledgeService
from app.llm_adapter import LLMAdapter
from app.store import SupportStore
from app.tools import ToolRegistry

store = SupportStore(db)
kb_service = KnowledgeService(db)
tools = ToolRegistry(db=db)
llm_adapter = LLMAdapter()
