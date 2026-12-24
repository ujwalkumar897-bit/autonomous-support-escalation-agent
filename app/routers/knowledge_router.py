from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import get_current_user, require_roles
from app.deps import kb_service, store
from app.knowledge import retrieve
from app.models import KnowledgeArticleCreate, KnowledgeArticleUpdate, UserPublic

router = APIRouter(prefix="/knowledge", tags=["Knowledge Base"])


@router.get("")
def list_knowledge(
    q: str | None = None,
    category: str | None = None,
    user: UserPublic = Depends(get_current_user),
):
    articles = kb_service.list_articles(user.org_id, category=category)
    if q:
        hits = retrieve(q, category_hint=category, limit=10, articles=articles)
        return {
            "query": q,
            "articles": [
                {"id": a.id, "org_id": a.org_id, "title": a.title, "text": a.text, "category": a.category, "score": score}
                for a, score in hits
            ],
        }
    return {
        "articles": [
            {"id": a.id, "org_id": a.org_id, "title": a.title, "text": a.text, "category": a.category, "score": 1.0}
            for a in articles
        ]
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_article(
    payload: KnowledgeArticleCreate,
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    try:
        art = kb_service.create_article(user.org_id, payload.id, payload.title, payload.text, payload.category)
        store.log_audit(user.org_id, user.username, "kb.created", "knowledge_article", art.id)
        return {"article": art}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.patch("/{article_id}")
def update_article(
    article_id: str,
    payload: KnowledgeArticleUpdate,
    user: UserPublic = Depends(require_roles("admin", "agent")),
):
    try:
        art = kb_service.update_article(user.org_id, article_id, payload.title, payload.text, payload.category)
        store.log_audit(user.org_id, user.username, "kb.updated", "knowledge_article", art.id)
        return {"article": art}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/{article_id}")
def delete_article(
    article_id: str,
    user: UserPublic = Depends(require_roles("admin")),
):
    try:
        kb_service.delete_article(user.org_id, article_id)
        store.log_audit(user.org_id, user.username, "kb.deleted", "knowledge_article", article_id)
        return {"deleted": article_id}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
