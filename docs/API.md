# API Reference

Interactive OpenAPI/Swagger documentation is available at `/docs` when running the server.

## Endpoint Groups
- **Auth (`/auth`)**: `POST /auth/login`, `POST /auth/register`, `GET /auth/me`, `POST /auth/logout`
- **Tickets (`/tickets`)**: `POST /tickets/triage`, `POST /tickets/triage/batch`, `GET /tickets`, `GET /tickets/{ticket_id}`, `PATCH /tickets/{ticket_id}/assign`, `PATCH /tickets/{ticket_id}/status`, `PATCH /tickets/{ticket_id}/resolve`
- **Knowledge (`/knowledge`)**: `GET /knowledge`, `POST /knowledge`, `PATCH /knowledge/{article_id}`, `DELETE /knowledge/{article_id}`
- **Tools (`/tools`)**: `GET /tools`, `POST /tools/{name}` (supports `Idempotency-Key` header)
- **Analytics & Admin**: `GET /analytics`, `GET /audit-logs`, `GET /organization`, `PATCH /organization`, `GET /users`, `PATCH /users/{username}`
