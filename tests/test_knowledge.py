from app.knowledge import retrieve


def test_retrieve_returns_relevant_articles():
    hits = retrieve("password reset link expired", category_hint="account", limit=2)
    assert len(hits) >= 1
    assert hits[0][0].id == "KB-101"
    assert hits[0][1] > 0


def test_retrieve_empty_query_returns_empty():
    assert retrieve("") == []
    assert retrieve("   ") == []


def test_retrieve_security_article():
    hits = retrieve("unauthorized access compromised credentials", category_hint="security", limit=2)
    assert any(article.category == "security" for article, _ in hits)
