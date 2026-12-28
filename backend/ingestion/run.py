"""Ingestion orchestrator: fetch -> normalize -> upsert -> emit change events."""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from urllib import request as urllib_request
from zoneinfo import ZoneInfo

from loguru import logger
from sqlalchemy import func, select

from db.models import IngestionCheckpoint, Property, PropertyEvent
from ingestion.adapters.base import NormalizedProperty, SourceAdapter


# Default HEAD validator: returns True when the photo URL responds 200 with an
# image/* body. Uses stdlib urllib so no extra dependency. The /fotos/ path is
# not behind Radware, so a plain HTTP HEAD passes; HEAD fetches headers only
# (the server ignores Range, so a ranged GET would pull the whole image -- we
# must NOT do that). Injected in tests.
_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def _default_validate_photo_url(url: str, timeout: float = 10.0) -> bool:
    """True when `url` is a reachable image. HEAD-only (no body downloaded)."""
    req = urllib_request.Request(url, method="HEAD", headers={"User-Agent": _UA})
    try:
        with urllib_request.urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            return resp.status == 200 and ctype.startswith("image/")
    except Exception as e:  # 404, DNS, timeout, etc. -> not a valid photo
        logger.debug(f"photo HEAD failed for {url}: {e}")
        return False


# Max concurrent photo HEAD requests. /fotos/ is NOT behind Radware, so plain
# HTTP is safe to parallelize (unlike browser detail-page fetches). Bounded so
# we don't open hundreds of sockets at once against the Caixa origin.
PHOTO_VALIDATION_CONCURRENCY = 16
MIN_SAFE_SNAPSHOT_RATIO = 0.70
PHOTO_RETRY_MAX_DAYS = 30


class SnapshotValidationError(RuntimeError):
    """Raised before writes when an authoritative source snapshot looks unsafe."""


async def _validate_photos_concurrently(
    urls: list[str],
    validate_photo_url: Callable[[str], bool],
    concurrency: int = PHOTO_VALIDATION_CONCURRENCY,
) -> list[bool]:
    """HEAD-validate a batch of photo URLs concurrently, preserving order.

    Each (sync, blocking) validator call runs in a worker thread via
    asyncio.to_thread; a semaphore bounds how many run at once. Returns one
    bool per input url (False on 404 / error / timeout).
    """
    if not urls:
        return []
    sem = asyncio.Semaphore(concurrency)

    async def _one(url: str) -> bool:
        async with sem:
            return await asyncio.to_thread(validate_photo_url, url)

    return await asyncio.gather(*[_one(u) for u in urls])


@dataclass
class IngestSummary:
    catalog_rows: int = 0
    active_before: int = 0
    inserted: int = 0
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    events_created: int = 0
    dates_updated: int = 0
    dates_failed: int = 0
    dates_deferred: int = 0
    details_attempted: int = 0
    details_deferred: int = 0
    documents_updated: int = 0
    edital_data_updated: int = 0
    bids_refreshed: int = 0
    browser_details_recovered: int = 0
    photos_attempted: int = 0
    photos_deferred: int = 0


def _preco_changed(old: float | None, new: float | None) -> bool:
    """True when the price changed by at least half a cent.

    A plain float `!=` treats representation noise as a real change, which
    would emit spurious price_change events on re-ingest. Comparing with a
    half-cent tolerance keeps the change-event history trustworthy.
    """
    if old is None or new is None:
        return old != new
    return abs(old - new) >= 0.005


def _photo_retry_delay(attempt_count: int) -> timedelta:
    """Exponential retry delay for a missing Caixa photo, capped at 30 days."""
    return timedelta(days=min(2 ** max(attempt_count - 1, 0), PHOTO_RETRY_MAX_DAYS))


def _needs_detail_fetch(
    existing: "Property | None", n: NormalizedProperty, now: datetime | None = None,
) -> bool:
    """True when we should try to resolve this listing's photo.

    Resolve on first ingest (no existing row) and when a row was seen before but
    never had its photo validated (detail_fetched=False). Do NOT re-check on
    every run -- photos rarely change, and re-validating hundreds of listings
    per UF per day is wasteful. A price change alone does NOT trigger a re-check.
    """
    if existing is None:
        return True
    if existing.detail_fetched:
        return False
    last_attempt = getattr(existing, "photo_last_attempt_at", None)
    attempt_count = int(getattr(existing, "photo_attempt_count", 0) or 0)
    if last_attempt is None or attempt_count == 0:
        return True
    if last_attempt.tzinfo is None:
        last_attempt = last_attempt.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    return current - last_attempt >= _photo_retry_delay(attempt_count)


AUCTION_DATES_TTL = timedelta(hours=24)
BID_STATUS_TTL = timedelta(hours=24)


def _needs_auction_dates(prop: Property, now: datetime) -> bool:
    """Whether a Caixa scheduled-sale page should be refreshed for dates."""
    scheduled_modalities = {"Leilão SFI", "Licitação Aberta"}
    if (
        prop.source != "caixa"
        or prop.modalidade not in scheduled_modalities
        or not prop.detail_url
    ):
        return False
    if prop.dates_fetched_at is None:
        return True
    # Only Leilão SFI exposes separate first/second praça prices. Licitação
    # Aberta has one scheduled date and uses the CSV's current minimum price.
    if prop.modalidade == "Leilão SFI" and prop.first_auction_price is None:
        return True
    fetched_at = prop.dates_fetched_at
    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=timezone.utc)
    return now - fetched_at >= AUCTION_DATES_TTL


def _needs_documents(prop: Property) -> bool:
    """Whether the official Caixa documents/facts are still incomplete."""
    document_modalities = {"Leilão SFI", "Licitação Aberta", "Venda Direta Online"}
    if not (
        prop.source == "caixa"
        and prop.modalidade in document_modalities
        and prop.detail_url
    ):
        return False

    edital_data = prop.edital_data or {}
    if prop.modalidade == "Venda Direta Online":
        # Direct sales have no property-specific auction notice or auctioneer.
        # Collect the matrícula, page facts and generic Caixa sale rules once.
        return bool(
            prop.matricula_url is None
            or not edital_data.get("propertyNumber")
            or not edital_data.get("paymentMethods")
        )

    return bool(
        prop.edital_url is None
        or prop.matricula_url is None
        or not edital_data
        or edital_data.get("commissionRate") is None
    )


def _needs_bid_status(prop: Property, now: datetime) -> bool:
    """Whether an official Caixa bid source should be consulted again."""
    if not (
        prop.source == "caixa"
        and prop.modalidade in {"Leilão SFI", "Venda Direta Online"}
        and prop.detail_url
    ):
        return False
    edital_data = prop.edital_data if isinstance(prop.edital_data, dict) else {}
    bid = edital_data.get("bid") if isinstance(edital_data.get("bid"), dict) else {}
    fetched_at = bid.get("fetchedAt")
    if not fetched_at:
        return True
    try:
        parsed = datetime.fromisoformat(str(fetched_at).replace("Z", "+00:00"))
    except ValueError:
        return True
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return now - parsed.astimezone(timezone.utc) >= BID_STATUS_TTL


def _order_detail_candidates(
    candidates: list[tuple], cursor: str = "",
) -> list[tuple]:
    """Resume a stable detail batch immediately after its durable cursor.

    Property ids provide a stable order. If candidates changed since the prior
    run, the first id greater than the cursor is used, wrapping at the end.
    """
    ordered = sorted(candidates, key=lambda candidate: candidate[0])
    if not ordered or not cursor:
        return ordered
    try:
        cursor_id = int(cursor)
    except ValueError:
        return ordered
    offset = next(
        (index for index, candidate in enumerate(ordered) if candidate[0] > cursor_id),
        0,
    )
    return ordered[offset:] + ordered[:offset]


def _validate_snapshot_size(raw_count: int, active_count: int) -> None:
    """Reject empty or abruptly truncated snapshots before any catalog write."""
    if raw_count == 0:
        raise SnapshotValidationError("authoritative snapshot returned zero rows")
    if active_count >= 20 and raw_count / active_count < MIN_SAFE_SNAPSHOT_RATIO:
        raise SnapshotValidationError(
            f"authoritative snapshot shrank from {active_count} active rows to "
            f"{raw_count} ({raw_count / active_count:.1%}); refusing catalog writes"
        )


SAO_PAULO = ZoneInfo("America/Sao_Paulo")


def _validate_list_date(
    list_date: date | None, max_age_days: int, today: date | None = None,
) -> None:
    """Reject a manually downloaded list that is undated, old or in the future.

    An old list would bring sold listings back and undo newer prices.
    """
    today = today or datetime.now(SAO_PAULO).date()
    if list_date is None:
        raise SnapshotValidationError("list has no generation date; download it again")
    age = (today - list_date).days
    if age < 0 or age > max_age_days:
        raise SnapshotValidationError(
            f"list generated on {list_date:%d/%m/%Y} is outside the accepted "
            f"window of {max_age_days} days; download it again"
        )


def _clear_auction_schedule(prop: Property) -> None:
    """Drop dates and prices that belong to the sale the listing has left."""
    prop.first_auction_at = None
    prop.second_auction_at = None
    prop.first_auction_price = None
    prop.second_auction_price = None
    prop.dates_fetched_at = None


def _read_detail_cursor(session_factory, source: str, uf: str) -> str:
    with session_factory() as session:
        checkpoint = session.execute(select(IngestionCheckpoint).where(
            IngestionCheckpoint.source == source,
            IngestionCheckpoint.uf == uf,
            IngestionCheckpoint.name == "details",
        )).scalar_one_or_none()
        return checkpoint.cursor if checkpoint else ""


def _save_detail_cursor(session, source: str, uf: str, cursor: str, now: datetime) -> None:
    checkpoint = session.execute(select(IngestionCheckpoint).where(
        IngestionCheckpoint.source == source,
        IngestionCheckpoint.uf == uf,
        IngestionCheckpoint.name == "details",
    )).scalar_one_or_none()
    if checkpoint is None:
        checkpoint = IngestionCheckpoint(
            source=source, uf=uf, name="details", cursor=cursor, updated_at=now,
        )
        session.add(checkpoint)
    else:
        checkpoint.cursor = cursor
        checkpoint.updated_at = now


def _apply_fields(prop: Property, n: NormalizedProperty) -> None:
    prop.uf = n.uf
    prop.city = n.city
    prop.neighborhood = n.neighborhood
    prop.address = n.address
    prop.property_type = n.property_type
    prop.area_m2 = n.area_m2
    prop.beds = n.beds
    prop.preco = n.preco
    prop.avaliacao = n.avaliacao
    prop.desconto_oficial = n.desconto_oficial
    prop.modalidade = n.modalidade
    prop.descricao_raw = n.descricao_raw
    prop.detail_url = n.detail_url
    prop.raw_payload = n.raw


async def ingest(
    session_factory,
    adapter: SourceAdapter,
    geocoder=None,
    limit: Optional[int] = None,
    date_limit: Optional[int] = None,
    validate_photo_url: Callable[[str], bool] = _default_validate_photo_url,
    fetch_auction_dates=None,
    fetch_official_bid_statuses=None,
    seen_at: Optional[datetime] = None,
) -> IngestSummary:
    """Reconcile one source snapshot with the catalog.

    seen_at: when the source published the snapshot. Defaults to now; a list
    downloaded by hand passes its own generation date, so the catalog never
    claims to be fresher than the list.
    """
    summary = IngestSummary()
    try:
        # fetch_raw_async keeps the Playwright session on this event loop so the
        # subsequent fetch_detail_html_async calls can reuse self._page. Adapters
        # without fetch_raw_async (minimal stubs) fall back to sync fetch_raw.
        fetch_raw_async = getattr(adapter, "fetch_raw_async", None)
        if fetch_raw_async is not None:
            raws = await fetch_raw_async()
        else:
            raws = adapter.fetch_raw()
        raw_count = len(raws)
        with session_factory() as session:
            active_before = session.scalar(select(func.count(Property.id)).where(
                Property.source == adapter.source,
                Property.uf == adapter.uf,
                Property.status == "active",
            )) or 0
        _validate_snapshot_size(raw_count, active_before)
        validate_snapshot = getattr(adapter, "validate_snapshot", None)
        if validate_snapshot is not None:
            validate_snapshot(raws)
        summary.catalog_rows = raw_count
        summary.active_before = active_before
        # Optional slice for partial runs (testing the photo path on a small
        # sample without a 30+ min full-UF run). None = process all rows.
        if limit is not None:
            raws = raws[:limit]
        seen_ids: list[str] = []
        now = datetime.now(timezone.utc)
        seen_at = seen_at or now
        # Properties whose photo still needs resolving this run (new or
        # not-yet-fetched). Collected during the upsert loop, then HEAD-validated
        # concurrently after the loop (see comment below) -- 649 sequential HEADs
        # took ~11 min; bounded concurrency cuts that to ~1 min. /fotos/ is not
        # Radware-guarded, so parallel plain HTTP is safe.
        pending_photos: list[tuple] = []  # (prop, photo_url)
        # (property_id, detail_url, never_fetched_date, requires_date).
        # Never-fetched dates are prioritized over TTL refreshes when an
        # operator supplies a temporary --date-limit.
        # Document-only modalities use the same paced detail-page request but
        # do not affect auction-date health metrics.
        pending_details: list[tuple[int, str, bool, bool, bool, dict]] = []

        with session_factory() as session:
            raw_ids = [raw.source_id for raw in raws]
            existing_by_id = {
                prop.source_id: prop
                for prop in session.execute(select(Property).where(
                    Property.source == adapter.source,
                    Property.source_id.in_(raw_ids),
                )).scalars()
            } if raw_ids else {}
            for raw in raws:
                n = adapter.normalize(raw)
                seen_ids.append(n.source_id)
                existing = existing_by_id.get(n.source_id)

                if existing is None:
                    prop = Property(
                        source=adapter.source, source_id=n.source_id,
                        status="active", first_seen_at=seen_at, last_seen_at=seen_at,
                    )
                    _apply_fields(prop, n)
                    if geocoder is not None:
                        coords = geocoder.geocode(prop.address)
                        if coords:
                            prop.lat, prop.lng = coords
                            prop.geocode_status = "ok"
                        else:
                            prop.geocode_status = "failed"
                    session.add(prop)
                    session.flush()
                    session.add(PropertyEvent(
                        property_id=prop.id, event_type="new", new_value=str(n.preco),
                    ))
                    summary.inserted += 1
                    summary.events_created += 1
                else:
                    events: list[PropertyEvent] = []
                    if _preco_changed(existing.preco, n.preco):
                        events.append(PropertyEvent(
                            property_id=existing.id, event_type="price_change",
                            old_value=str(existing.preco), new_value=str(n.preco),
                        ))
                    if (existing.modalidade or "") != (n.modalidade or ""):
                        events.append(PropertyEvent(
                            property_id=existing.id, event_type="praca_change",
                            old_value=existing.modalidade, new_value=n.modalidade,
                        ))
                        _clear_auction_schedule(existing)
                    _apply_fields(existing, n)
                    existing.last_seen_at = seen_at
                    existing.status = "active"
                    for ev in events:
                        session.add(ev)
                    if events:
                        summary.updated += 1
                        summary.events_created += len(events)
                    else:
                        summary.unchanged += 1
                    prop = existing

                # Photo URL is derived from source_id in normalize()
                # (build_photo_url), so there is no detail-page browser fetch.
                # We HEAD-validate the derived URL: the /fotos/ path is not
                # behind Radware, so a plain HTTP HEAD passes and fetches headers
                # only (no image bytes). Validation is batched and run
                # concurrently after the upsert loop; a 200 image persists
                # photo_url + detail_fetched=True, a 404/failure leaves both
                # unset so the next run retries.
                if _needs_detail_fetch(existing, n, now) and n.photo_url:
                    pending_photos.append((prop, n.photo_url))
                elif not prop.detail_fetched and n.photo_url:
                    summary.photos_deferred += 1
                requires_date = _needs_auction_dates(prop, now)
                requires_bid = _needs_bid_status(prop, now)
                if requires_date or _needs_documents(prop) or requires_bid:
                    pending_details.append((
                        prop.id, prop.detail_url,
                        requires_date and prop.dates_fetched_at is None,
                        requires_date,
                        requires_bid,
                        {
                            "sourceId": prop.source_id,
                            "address": prop.address,
                            "matricula": prop.matricula,
                            "modalidade": prop.modalidade,
                            "editalData": prop.edital_data or {},
                        },
                    ))

            # Removed detection is valid only for a complete source snapshot.
            # A --limit smoke test intentionally sees only a prefix and must
            # never mark every omitted production row as removed.
            if seen_ids and limit is None:
                stale = session.execute(
                    select(Property).where(
                        Property.source == adapter.source,
                        Property.uf == adapter.uf,
                        Property.status == "active",
                        Property.source_id.notin_(seen_ids),
                    )
                ).scalars().all()
                for prop in stale:
                    prop.status = "removed"
                    session.add(PropertyEvent(
                        property_id=prop.id, event_type="removed", old_value="active",
                    ))
                    summary.removed += 1
                    summary.events_created += 1

            # Resolve photos for everything collected above, concurrently.
            # Run after the upsert + removed-detection loops so the DB work is
            # done first and the (network-bound) HEADs don't block it. Results
            # are applied before commit so a 404 just leaves the row unfetched
            # for a next-run retry.
            if pending_photos:
                summary.photos_attempted = len(pending_photos)
                urls = [url for _, url in pending_photos]
                results = await _validate_photos_concurrently(urls, validate_photo_url)
                for (prop, url), ok in zip(pending_photos, results):
                    if ok:
                        prop.photo_url = url
                        prop.detail_fetched = True
                        prop.photo_attempt_count = 0
                    else:
                        prop.photo_attempt_count = (prop.photo_attempt_count or 0) + 1
                    prop.photo_last_attempt_at = now

            session.commit()

        # Date enrichment is deliberately outside the upsert transaction: a
        # slow Caixa response must not hold database locks. All Leilão SFI and
        # Licitação Aberta rows missing/stale by 24h are eligible. Bounded runs
        # rotate the starting point daily so an unavailable page cannot starve
        # the rest of the catalog forever. The
        # adapter paces requests and opens a circuit on repeated HTTP 429s.
        if pending_details and date_limit != 0:
            detail_cursor = _read_detail_cursor(
                session_factory, adapter.source, adapter.uf or "",
            ) if date_limit is not None else ""
            pending_details = _order_detail_candidates(pending_details, detail_cursor)
            selected_details = (
                pending_details if date_limit is None else pending_details[:date_limit]
            )
            summary.details_attempted = len(selected_details)
            summary.details_deferred = len(pending_details) - len(selected_details)
            summary.dates_deferred = sum(
                1 for candidate in pending_details[len(selected_details):]
                if candidate[3]
            )
            if fetch_auction_dates is None:
                fetch_auction_dates = getattr(
                    adapter, "fetch_detail_results_async", None,
                )
            if fetch_auction_dates is None:
                raise RuntimeError(
                    f"{adapter.source} has detail candidates but no detail enricher"
                )
            urls = [candidate[1] for candidate in selected_details]
            detail_results = await fetch_auction_dates(urls)

            # The headed Chrome context used to obtain the CSV has already
            # passed Caixa's bot manager. Retry only the fast HTTP client's
            # unresolved pages through that trusted session, while preserving
            # the health failure for anything that remains unavailable.
            failed_indexes = [
                index for index, result in enumerate(detail_results)
                if result is None
            ]
            browser_recover = getattr(
                adapter, "recover_detail_results_async", None,
            )
            if failed_indexes and browser_recover is not None:
                failed_urls = [urls[index] for index in failed_indexes]
                logger.info(
                    "Retrying {} unresolved Caixa detail pages through the "
                    "trusted browser session",
                    len(failed_urls),
                )
                try:
                    browser_results = await browser_recover(failed_urls)
                except Exception as exc:
                    logger.warning("Trusted browser detail recovery failed: {}", exc)
                    browser_results = []
                for index, result in zip(failed_indexes, browser_results):
                    if result is not None:
                        detail_results[index] = result
                        summary.browser_details_recovered += 1
                logger.info(
                    "Trusted browser detail recovery: {}/{} recovered",
                    summary.browser_details_recovered, len(failed_urls),
                )

            # Caixa hosts Venda Online bids itself; those are attached while
            # fetching the detail page above. In Leilao SFI, Caixa delegates
            # bidding to the official auctioneer named in the notice. Resolve
            # only supported official auctioneers and keep the aligned result
            # best-effort so a temporary source outage never erases a previous
            # verified value.
            sfi_indexes: list[int] = []
            sfi_candidates: list[dict] = []
            for index, (candidate, result) in enumerate(
                zip(selected_details, detail_results)
            ):
                metadata = candidate[5]
                if (
                    not candidate[4]
                    or metadata.get("modalidade") != "Leilão SFI"
                    or not isinstance(result, dict)
                ):
                    continue
                combined_edital = {
                    **(metadata.get("editalData") or {}),
                    **(result.get("edital_data") or {}),
                }
                sfi_indexes.append(index)
                sfi_candidates.append({**metadata, "editalData": combined_edital})
            if sfi_candidates:
                if fetch_official_bid_statuses is None:
                    fetch_official_bid_statuses = getattr(
                        adapter, "fetch_official_bid_statuses_async", None,
                    )
                if fetch_official_bid_statuses is None:
                    logger.warning(
                        "{} has SFI bid candidates but no bid enricher",
                        adapter.source,
                    )
                    bid_results = [None] * len(sfi_candidates)
                else:
                    bid_results = await fetch_official_bid_statuses(sfi_candidates)
                for index, bid_status in zip(sfi_indexes, bid_results):
                    if bid_status is not None and detail_results[index] is not None:
                        detail_results[index].setdefault("edital_data", {})["bid"] = bid_status

            with session_factory() as session:
                for (property_id, _, _, requires_date, _, _), result in zip(
                    selected_details, detail_results,
                ):
                    prop = session.get(Property, property_id)
                    if prop is None:
                        continue
                    if result is None:
                        if requires_date:
                            summary.dates_failed += 1
                        continue
                    if isinstance(result, tuple):  # compatibility for injected adapters
                        prop.first_auction_at, prop.second_auction_at = result
                        returned_dates = any(result)
                    else:
                        returned_dates = bool(
                            result.get("first_auction_at")
                            or result.get("second_auction_at")
                        )
                        if returned_dates:
                            prop.first_auction_at = result.get("first_auction_at")
                            prop.second_auction_at = result.get("second_auction_at")
                            prop.first_auction_price = result.get("first_auction_price")
                            prop.second_auction_price = result.get("second_auction_price")
                        previous_documents = (
                            prop.matricula, prop.edital_url, prop.matricula_url,
                        )
                        previous_edital_data = (
                            prop.edital_data if isinstance(prop.edital_data, dict) else {}
                        )
                        prop.matricula = result.get("matricula") or prop.matricula
                        prop.edital_url = result.get("edital_url") or prop.edital_url
                        prop.matricula_url = (
                            result.get("matricula_url") or prop.matricula_url
                        )
                        incoming_edital_data = result.get("edital_data") or {}
                        if incoming_edital_data:
                            merged_edital_data = {
                                **previous_edital_data,
                                **incoming_edital_data,
                            }
                            old_alerts = previous_edital_data.get("alerts", [])
                            new_alerts = incoming_edital_data.get("alerts", [])
                            if not isinstance(old_alerts, list):
                                old_alerts = []
                            if not isinstance(new_alerts, list):
                                new_alerts = []
                            combined_alerts = list(dict.fromkeys([
                                *old_alerts, *new_alerts,
                            ]))
                            if combined_alerts:
                                merged_edital_data["alerts"] = combined_alerts
                            prop.edital_data = merged_edital_data
                        if previous_documents != (
                            prop.matricula, prop.edital_url, prop.matricula_url,
                        ):
                            summary.documents_updated += 1
                        if previous_edital_data != prop.edital_data:
                            summary.edital_data_updated += 1
                        if incoming_edital_data.get("bid") is not None:
                            summary.bids_refreshed += 1
                    if requires_date:
                        if not returned_dates:
                            summary.dates_failed += 1
                        else:
                            prop.dates_fetched_at = now
                            summary.dates_updated += 1
                if date_limit is not None and selected_details:
                    _save_detail_cursor(
                        session, adapter.source, adapter.uf or "",
                        str(selected_details[-1][0]), now,
                    )
                session.commit()
    finally:
        # Adapters that own a browser session (CaixaCsvAdapter) expose close_async
        # (preferred, same event loop) or close (sync fallback). Others don't.
        # Guard so we never leak a session even on exception.
        close_async = getattr(adapter, "close_async", None)
        if close_async is not None:
            await close_async()
        else:
            close = getattr(adapter, "close", None)
            if close is not None:
                close()

    logger.info(
        f"Ingest[{adapter.source}/{adapter.uf}]: "
        f"catalog={summary.catalog_rows} active_before={summary.active_before} "
        f"+{summary.inserted} ~{summary.updated} -{summary.removed} "
        f"={summary.unchanged} events={summary.events_created} "
        f"dates={summary.dates_updated}/{summary.dates_failed}failed/"
        f"{summary.dates_deferred}deferred documents={summary.documents_updated} "
        f"details={summary.details_attempted}attempted/"
        f"{summary.details_deferred}deferred "
        f"edital_data={summary.edital_data_updated} "
        f"bids={summary.bids_refreshed} "
        f"browser_recovered={summary.browser_details_recovered}"
        f" photos={summary.photos_attempted}attempted/"
        f"{summary.photos_deferred}deferred"
    )
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ingest auction listings into the catalog.")
    parser.add_argument("--source", default="caixa", help="Source adapter (default: caixa)")
    parser.add_argument("--uf", default="PR", help="State code, e.g. PR (default: PR)")
    parser.add_argument("--file", default=None, help="Local CSV path to ingest instead of fetching")
    parser.add_argument(
        "--max-age-days", type=int, default=None,
        help="With --file, refuse a list generated more than N days ago",
    )
    parser.add_argument("--geocode", action="store_true", help="Geocode new rows via Nominatim")
    return parser


def _build_adapter(args):
    from ingestion.adapters.caixa_csv import CaixaCsvAdapter

    if args.source != "caixa":
        raise SystemExit(f"Unknown source: {args.source}")
    csv_bytes = Path(args.file).read_bytes() if args.file else None
    return CaixaCsvAdapter(uf=args.uf, csv_bytes=csv_bytes)


def run_cli(
    argv=None,
    session_factory=None,
    validate_photo_url: Callable[[str], bool] = _default_validate_photo_url,
    fetch_auction_dates=None,
) -> IngestSummary:
    args = build_parser().parse_args(argv)
    seen_at = None
    if args.file:
        from ingestion.adapters.caixa_csv import parse_list_date

        list_date = parse_list_date(Path(args.file).read_bytes())
        if args.max_age_days is not None:
            _validate_list_date(list_date, args.max_age_days)
        if list_date is not None:
            seen_at = datetime.combine(list_date, time(12), tzinfo=SAO_PAULO)
    if session_factory is None:
        from db.base import get_engine, init_db, make_session_factory

        engine = get_engine()
        init_db(engine)
        session_factory = make_session_factory(engine)

    geocoder = None
    if args.geocode:
        from ingestion.geocode import NominatimClient

        geocoder = NominatimClient()

    adapter = _build_adapter(args)
    return asyncio.run(ingest(
        session_factory, adapter, geocoder=geocoder,
        validate_photo_url=validate_photo_url,
        fetch_auction_dates=fetch_auction_dates,
        # A list downloaded by a person is the whole input: the protected Caixa
        # detail pages are not opened, and known dates and documents are kept.
        date_limit=0 if args.file else None,
        seen_at=seen_at,
    ))


def main() -> None:  # pragma: no cover - thin CLI wrapper
    summary = run_cli()
    logger.info(f"Done: {summary}")


if __name__ == "__main__":  # pragma: no cover
    main()
