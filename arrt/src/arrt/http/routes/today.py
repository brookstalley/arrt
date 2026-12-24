"""The first page's routes: what today shows of the library, and what was found beyond it."""

from fastapi import APIRouter, Request

from arrt.http.models import (
    RegionOut,
    ScanToCheckOut,
    TodayAnniversaryOut,
    TodayDetailOut,
    TodayFindsOut,
    TodayLeadOut,
    TodayOut,
    TodayThreadOut,
    TodayUnseenOut,
    WallRefOut,
    WorkOut,
)
from arrt.http.routes.common import API_PREFIX, services_of
from arrt.http.routes.shapes import instant_out, offered_work_out, reason_out, work_out

router = APIRouter(prefix=API_PREFIX)


@router.get("/today")
def get_today(request: Request) -> TodayOut:
    """A picture chosen for today and why, and the ways on from it.

    The same all day in the household's time zone, and another tomorrow. Read
    from the catalogue and the walls' reports alone: no network, no model.
    """
    today = services_of(request).today.today()

    def card(work_id: str) -> WorkOut:
        return work_out(today.cards[work_id])

    return TodayOut(
        date=today.date.isoformat(),
        lead=(
            None
            if today.lead is None
            else TodayLeadOut(
                work=card(today.lead.work_id),
                why=reason_out(today.lead.why),
                wall=(
                    None if today.lead.wall is None else WallRefOut(wall_id=today.lead.wall.wall_id, name=today.lead.wall.name)
                ),
            )
        ),
        detail=(
            None
            if today.detail is None
            else TodayDetailOut(
                work=card(today.detail.work_id),
                region=RegionOut(
                    x=today.detail.region.x,
                    y=today.detail.region.y,
                    width=today.detail.region.width,
                    height=today.detail.region.height,
                ),
            )
        ),
        thread=(
            None
            if today.thread is None
            else TodayThreadOut(
                kind=str(today.thread.shared.kind),
                value=today.thread.shared.value or "",
                works=[card(work_id) for work_id in today.thread.work_ids],
            )
        ),
        unseen=[TodayUnseenOut(work=card(each.work_id), last_hung_at=instant_out(each.last_hung_at)) for each in today.unseen],
        anniversary=(
            None
            if today.anniversary is None
            else TodayAnniversaryOut(
                years=today.anniversary.years, works=[card(work_id) for work_id in today.anniversary.work_ids]
            )
        ),
        waiting=today.waiting,
        scans_to_check=[ScanToCheckOut(artwork_id=each.artwork_id, title=each.title) for each in today.scans_to_check],
    )


@router.get("/today/finds")
def get_today_finds(request: Request) -> TodayFindsOut:
    """Works not held that today offers, each with why. Read from what a daily job gathered: Wikidata is not asked here."""
    view = services_of(request).finds.today()
    return TodayFindsOut(
        finds=[offered_work_out(offer) for offer in view.offers],
        state=str(view.state),
        reason=None if view.reason is None else str(view.reason),
    )
