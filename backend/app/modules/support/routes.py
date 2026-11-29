"""Support ticket routes. HTTP layer only — logic lives in
service.py.

Two routers:

- `router` (the manifest router, mounted at /api/support): the
  member face. Every route rides the support FEATURE module gate
  (require_module), and the service scopes everything to the
  caller's own tickets — a foreign id is a 404, never an oracle.
- `admin_router` (mounted by main.py at /api/admin): the support
  desk. Operator-only on every route; replies and status changes
  are audited.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core import turnstile
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import CurrentUser, require_module, require_operator
from app.core.rate_limit import (
    client_ip as client_ip_from,
    contact_email_rate_limiter,
    contact_rate_limiter,
)
from app.core.security import (
    FORM_TOKEN_MIN_SECONDS,
    FORM_TOKEN_TTL_MINUTES,
    create_form_token,
    form_token_age_seconds,
)
from app.modules.core import audit
from app.modules.support import contact, schemas, service

router = APIRouter()
admin_router = APIRouter()

_support_module = require_module("support")


def _as_http(exc: Exception) -> HTTPException:
    if isinstance(exc, service.SupportNotFound):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
    )


@router.get("/health", response_model=dict[str, str])
def module_health() -> dict[str, str]:
    return {"module": "support", "status": "ok"}


# -- public contact door (row 384) ------------------------------------------------------
#
# Deliberately NOT behind the support module gate or any login:
# this door exists for the visitor who has no account — very
# often because they are locked out of it. Its protections are
# the visitor traps (contact.py + the layers below), not a
# session.

CONTACT_FORM_COOKIE = "tv-contact-form"
_CONTACT_PURPOSE = "contact_form"


@router.get("/contact-gate", response_model=schemas.ContactGateView)
def contact_gate(response: Response):
    """The contact door's public posture: the Turnstile site key
    (empty while unarmed), plus the fill-time stamp cookie —
    the same pattern as the signup door's gate (row 383)."""
    response.set_cookie(
        CONTACT_FORM_COOKIE,
        create_form_token(_CONTACT_PURPOSE),
        max_age=FORM_TOKEN_TTL_MINUTES * 60,
        httponly=True,
        samesite="lax",
        secure=settings.app_base_url.startswith("https://"),
        path="/",
    )
    return {"turnstile_site_key": turnstile.site_key()}


@router.post(
    "/contact",
    response_model=schemas.ContactAnswer,
    status_code=status.HTTP_202_ACCEPTED,
)
def submit_contact(
    payload: schemas.ContactWrite,
    request: Request,
    db: Session = Depends(get_db),
):
    """Take one public contact submission. The answer is ALWAYS
    'confirmation_sent' for anything that isn't throttled or a
    failed bot check: whether the screens parked it as pending
    or silently refused it is never disclosed (contact.py)."""
    client_ip = client_ip_from(request) or "unknown"
    ip_key = f"contact-ip:{client_ip}"
    email_key = f"contact-email:{payload.email.strip().lower()}"
    for limiter, key in (
        (contact_rate_limiter, ip_key),
        (contact_email_rate_limiter, email_key),
    ):
        retry_after = limiter.retry_after(db, key)
        if retry_after is not None:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many messages from this connection. "
                "Wait a while and try again.",
                headers={"Retry-After": str(retry_after)},
            )
    contact_rate_limiter.record_hit(db, ip_key)
    contact_email_rate_limiter.record_hit(db, email_key)
    accepted = schemas.ContactAnswer(status="confirmation_sent")
    # Honeypot: filled means a bot — accept the answer, drop
    # the submission.
    if payload.website.strip():
        return accepted
    # Fill-time: a stamped browser submitting inside the
    # minimum (or with a forged/expired stamp) is a replay.
    form_cookie = request.cookies.get(CONTACT_FORM_COOKIE)
    if form_cookie:
        age = form_token_age_seconds(form_cookie, _CONTACT_PURPOSE)
        if age is None or age < FORM_TOKEN_MIN_SECONDS:
            return accepted
    # Turnstile, while armed: a failed verdict is the one
    # refusal the door says out loud (the signup door's shape).
    if turnstile.armed():
        rejected = HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="That message couldn't be accepted. "
            "Reload the page and try again.",
        )
        if not payload.turnstile_token:
            raise rejected
        try:
            verdict = turnstile.verify(payload.turnstile_token, client_ip)
        except turnstile.TurnstileUnavailable as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The bot check is unavailable right now. "
                "Try again in a minute.",
            ) from exc
        if not verdict:
            raise rejected
    contact.submit(
        db,
        name=payload.name.strip(),
        email=payload.email.strip(),
        subject=payload.subject.strip(),
        message=payload.message.strip(),
        locale=payload.locale,
    )
    return accepted


@router.post("/contact/confirm", response_model=schemas.ContactAnswer)
def confirm_contact(
    payload: schemas.ContactConfirm,
    db: Session = Depends(get_db),
):
    """The confirmation click: a live token creates the guest
    ticket and notifies the desk. Anything else is one generic
    refusal."""
    if not contact.confirm(db, payload.token.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="That confirmation link isn't valid any more. "
            "Send the message again from the contact page.",
        )
    return schemas.ContactAnswer(status="confirmed")


# -- member face ------------------------------------------------------------------------


@router.get("/stats", response_model=schemas.SupportStats)
def support_stats(
    user: CurrentUser = Depends(_support_module),
    db: Session = Depends(get_db),
):
    """The Open tickets panel stat: my tickets not yet closed."""
    return service.stats(db, user.id)


@router.post(
    "/tickets",
    response_model=schemas.TicketDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_ticket(
    payload: schemas.TicketCreate,
    user: CurrentUser = Depends(_support_module),
    db: Session = Depends(get_db),
):
    try:
        return service.create_ticket(
            db, user, subject=payload.subject, body=payload.body
        )
    except service.SupportError as exc:
        raise _as_http(exc)


@router.get("/tickets", response_model=list[schemas.TicketSummary])
def my_tickets(
    user: CurrentUser = Depends(_support_module),
    db: Session = Depends(get_db),
):
    """My tickets only, newest activity first."""
    return service.list_my_tickets(db, user.id)


@router.get("/tickets/{ticket_id}", response_model=schemas.TicketDetail)
def my_ticket(
    ticket_id: uuid.UUID,
    user: CurrentUser = Depends(_support_module),
    db: Session = Depends(get_db),
):
    try:
        return service.get_my_ticket(db, user.id, ticket_id)
    except service.SupportError as exc:
        raise _as_http(exc)


@router.post("/tickets/{ticket_id}/close", response_model=schemas.TicketDetail)
def close_ticket(
    ticket_id: uuid.UUID,
    user: CurrentUser = Depends(_support_module),
    db: Session = Depends(get_db),
):
    """Row 385: the owner closes their own ticket. The desk's
    set_status stays operator-only; this is the member face's
    own lever, owner-scoped in the service."""
    try:
        return service.close_my_ticket(db, user, ticket_id)
    except service.SupportError as exc:
        raise _as_http(exc)


@router.post("/tickets/{ticket_id}/messages", response_model=schemas.TicketDetail)
def reply_to_ticket(
    ticket_id: uuid.UUID,
    payload: schemas.MessageWrite,
    user: CurrentUser = Depends(_support_module),
    db: Session = Depends(get_db),
):
    try:
        return service.add_user_message(db, user, ticket_id, body=payload.body)
    except service.SupportError as exc:
        raise _as_http(exc)


@router.get("/videos", response_model=list[schemas.HelpVideoPublic])
def published_videos(
    user: CurrentUser = Depends(_support_module),
    db: Session = Depends(get_db),
):
    """The How-to videos tab's list: published walkthroughs
    only (drafts are the operator face's, below)."""
    return service.list_published_videos(db)


# -- operator face (support desk) ----------------------------------------------------------


@admin_router.get("/support/tickets", response_model=list[schemas.AdminTicketSummary])
def admin_list_tickets(
    status_filter: str = Query(default="", alias="status"),
    _operator: CurrentUser = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """Every ticket, newest activity first; ?status= filters."""
    try:
        return service.list_all_tickets(db, status_filter)
    except service.SupportError as exc:
        raise _as_http(exc)


@admin_router.get(
    "/support/tickets/{ticket_id}", response_model=schemas.AdminTicketDetail
)
def admin_get_ticket(
    ticket_id: uuid.UUID,
    _operator: CurrentUser = Depends(require_operator),
    db: Session = Depends(get_db),
):
    try:
        return service.get_ticket_admin(db, ticket_id)
    except service.SupportError as exc:
        raise _as_http(exc)


@admin_router.post(
    "/support/tickets/{ticket_id}/messages",
    response_model=schemas.AdminTicketDetail,
)
def admin_reply(
    ticket_id: uuid.UUID,
    payload: schemas.MessageWrite,
    operator: CurrentUser = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """Operator reply: moves the ticket to under review and
    notifies the owner (in the reply's own commit, in the
    service)."""
    try:
        result = service.add_operator_message(
            db, operator, ticket_id, body=payload.body
        )
    except service.SupportError as exc:
        raise _as_http(exc)
    audit.record(
        db,
        operator,
        action="support.reply",
        target=str(ticket_id),
        detail={"ticket_id": str(ticket_id)},
    )
    return result


@admin_router.post(
    "/support/tickets/{ticket_id}/status",
    response_model=schemas.AdminTicketDetail,
)
def admin_set_status(
    ticket_id: uuid.UUID,
    payload: schemas.StatusWrite,
    operator: CurrentUser = Depends(require_operator),
    db: Session = Depends(get_db),
):
    try:
        result = service.set_status(db, operator, ticket_id, status=payload.status)
    except service.SupportError as exc:
        raise _as_http(exc)
    audit.record(
        db,
        operator,
        action="support.status",
        target=str(ticket_id),
        detail={"ticket_id": str(ticket_id), "status": payload.status},
    )
    return result


# -- operator face (how-to videos) ---------------------------------------------------------


@admin_router.get("/support/videos", response_model=list[schemas.AdminHelpVideo])
def admin_list_videos(
    _operator: CurrentUser = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """Every video on the list, drafts included."""
    return service.list_all_videos(db)


@admin_router.post(
    "/support/videos",
    response_model=schemas.AdminHelpVideo,
    status_code=status.HTTP_201_CREATED,
)
def admin_create_video(
    payload: schemas.HelpVideoWrite,
    operator: CurrentUser = Depends(require_operator),
    db: Session = Depends(get_db),
):
    try:
        result = service.create_video(
            db,
            title=payload.title,
            summary=payload.summary,
            youtube=payload.youtube,
            section=payload.section,
            category=payload.category,
            sort_order=payload.sort_order,
            is_published=payload.is_published,
        )
    except service.SupportError as exc:
        raise _as_http(exc)
    audit.record(
        db,
        operator,
        action="support.video_create",
        target=str(result["id"]),
        detail={"video_id": str(result["id"]), "section": payload.section},
    )
    return result


@admin_router.put(
    "/support/videos/{video_id}", response_model=schemas.AdminHelpVideo
)
def admin_update_video(
    video_id: uuid.UUID,
    payload: schemas.HelpVideoWrite,
    operator: CurrentUser = Depends(require_operator),
    db: Session = Depends(get_db),
):
    try:
        result = service.update_video(
            db,
            video_id,
            title=payload.title,
            summary=payload.summary,
            youtube=payload.youtube,
            section=payload.section,
            category=payload.category,
            sort_order=payload.sort_order,
            is_published=payload.is_published,
        )
    except service.SupportError as exc:
        raise _as_http(exc)
    audit.record(
        db,
        operator,
        action="support.video_update",
        target=str(video_id),
        detail={"video_id": str(video_id), "section": payload.section},
    )
    return result


@admin_router.delete(
    "/support/videos/{video_id}", status_code=status.HTTP_204_NO_CONTENT
)
def admin_delete_video(
    video_id: uuid.UUID,
    operator: CurrentUser = Depends(require_operator),
    db: Session = Depends(get_db),
):
    try:
        service.delete_video(db, video_id)
    except service.SupportError as exc:
        raise _as_http(exc)
    audit.record(
        db,
        operator,
        action="support.video_delete",
        target=str(video_id),
        detail={"video_id": str(video_id)},
    )
    return None
