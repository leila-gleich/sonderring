"""
Views for the Potential Trips (Pre-Trip Polling & Consensus) module.

Supports:
- Organizer creation & management of Potential Trips with modular sections:
  Dates, Places, optional Constraints, and opt-in Sonderring Dimensions (Stay, Move, Taste, Play).
- Cost per night, total cost, and plain-text additional notes on both the poll and individual options.
- Zero-signup public polling via shareable capability URL (/plan/<share_token>/) with signed edit cookies.
- Upvote/downvote (dimensions), availability/interest voting (dates/places), and per-option or general comments.
- In-place locking of Dates & Place to smoothly move to Step 2 (finding Stay/lodging) on the same link.
- One-click conversion into a full TripSpace carrying over selected options into Stay/Move/Taste/Play items.
"""

import datetime
import json
from decimal import Decimal, InvalidOperation
from collections import Counter

from django.conf import settings
from django.contrib import messages
from django.core.signing import BadSignature
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from .models import (
    Trip, TripMember, Stay, Move, Taste, Play,
    PotentialTrip, TripPoll, PollParticipant, PollOption, PollVote, PollComment,
)
from .views import (
    get_current_user,
    get_demo_users,
    get_client_ip,
    is_rate_limited,
    increment_rate_limit,
)


# ==========================================
# Constants & Metadata
# ==========================================

SECTION_META = {
    'DATE': {
        'key': 'DATE',
        'slug': 'dates',
        'label': 'Potential Dates',
        'short_label': 'Dates',
        'icon': '📅',
        'toggle_field': 'enable_dates',
        'placeholder_title': 'e.g. Jan 15 – 18 (MLK Weekend)',
        'placeholder_subtitle': 'e.g. Fri – Mon (3 nights)',
        'subtypes': [],
    },
    'PLACE': {
        'key': 'PLACE',
        'slug': 'places',
        'label': 'Potential Places',
        'short_label': 'Places',
        'icon': '📍',
        'toggle_field': 'enable_places',
        'placeholder_title': 'e.g. Lake Arrowhead',
        'placeholder_subtitle': 'e.g. 1.5–2.5 hrs drive',
        'subtypes': [],
    },
    'STAY': {
        'key': 'STAY',
        'slug': 'stay',
        'label': 'Stay',
        'short_label': 'Stay',
        'icon': '🏨',
        'toggle_field': 'enable_stay',
        'placeholder_title': 'e.g. A-Frame Pine Cabin w/ Hot Tub',
        'placeholder_subtitle': 'e.g. 4 bed · 8 guests',
        'subtypes': ['Home', 'Hotel', 'Apartment', 'Room', 'Bed'],
    },
    'MOVE': {
        'key': 'MOVE',
        'slug': 'move',
        'label': 'Move',
        'short_label': 'Move',
        'icon': '✈️',
        'toggle_field': 'enable_move',
        'placeholder_title': 'e.g. Carpool from LA (2 SUVs)',
        'placeholder_subtitle': 'e.g. Depart Fri 4pm',
        'subtypes': ['Car', 'Planes', 'Trains'],
    },
    'TASTE': {
        'key': 'TASTE',
        'slug': 'taste',
        'label': 'Taste',
        'short_label': 'Taste',
        'icon': '🍽️',
        'toggle_field': 'enable_taste',
        'placeholder_title': 'e.g. Stone Creek Bistro',
        'placeholder_subtitle': 'e.g. Saturday group dinner · $$',
        'subtypes': ['Food', 'Drink'],
    },
    'PLAY': {
        'key': 'PLAY',
        'slug': 'play',
        'label': 'Play',
        'short_label': 'Play',
        'icon': '🎭',
        'toggle_field': 'enable_play',
        'placeholder_title': 'e.g. Snow Valley Tubing & Lake Hike',
        'placeholder_subtitle': 'e.g. Half day · $',
        'subtypes': ['Outdoors', 'Tours', 'Events', 'Sightseeing', 'Other'],
    },
}

DIMENSION_ORDER = ['STAY', 'MOVE', 'TASTE', 'PLAY']

DAYS_OF_WEEK = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
DAY_NORMALIZE_MAP = {
    'mon': 'Mon', 'monday': 'Mon',
    'tue': 'Tue', 'tues': 'Tue', 'tuesday': 'Tue',
    'wed': 'Wed', 'weds': 'Wed', 'wednesday': 'Wed',
    'thu': 'Thu', 'thur': 'Thu', 'thurs': 'Thu', 'thursday': 'Thu',
    'fri': 'Fri', 'friday': 'Fri',
    'sat': 'Sat', 'saturday': 'Sat',
    'sun': 'Sun', 'sunday': 'Sun',
}

STANDARD_TRANSPORT_TIME_OPTIONS = ['1–2 hrs', '2–3 hrs', '3–4 hrs', '4+ hrs']
LENGTH_CHOICES = ['Thu – Mon', 'Fri – Sun', 'Long Weekend (3–4 nights)', 'Full Week (5+ nights)', 'Flexible / Depends']
TRAVEL_TIME_CHOICES = list(STANDARD_TRANSPORT_TIME_OPTIONS)

TOGGLE_SLUG_TO_FIELD = {
    'dates': 'enable_dates',
    'places': 'enable_places',
    'flexibility': 'enable_flexibility',
    'transport_time': 'enable_transport_time',
    'constraints': 'enable_constraints',
    'stay': 'enable_stay',
    'move': 'enable_move',
    'taste': 'enable_taste',
    'play': 'enable_play',
}


def _format_date_range_label(start_date, end_date):
    if start_date and end_date:
        if start_date == end_date:
            return start_date.strftime('%b %d, %Y')
        if start_date.year == end_date.year:
            if start_date.month == end_date.month:
                return f"{start_date.strftime('%b %d')} – {end_date.strftime('%d, %Y')}"
            return f"{start_date.strftime('%b %d')} – {end_date.strftime('%b %d, %Y')}"
        return f"{start_date.strftime('%b %d, %Y')} – {end_date.strftime('%b %d, %Y')}"
    if start_date:
        return start_date.strftime('%b %d, %Y')
    return ''


def _parse_date_rows(request):
    """
    Parses structured date range rows (optional date_opt_id[], date_start[], date_end[]).
    Requires both start_date and end_date (with end_date >= start_date); title is auto-formatted from the date range.
    """
    opt_ids = request.POST.getlist('date_opt_id')
    starts = request.POST.getlist('date_start')
    ends = request.POST.getlist('date_end')
    count = max(len(starts), len(ends))
    rows = []
    for idx in range(count):
        raw_id = (opt_ids[idx] if idx < len(opt_ids) else '').strip()
        raw_s = (starts[idx] if idx < len(starts) else '').strip()
        raw_e = (ends[idx] if idx < len(ends) else '').strip()
        if not raw_s and not raw_e:
            continue
        if not raw_s or not raw_e:
            return [], "Each date option requires both a start date and an end date."
        s_date = parse_date(raw_s)
        e_date = parse_date(raw_e)
        if not s_date or not e_date:
            return [], "Please enter valid start and end dates for each date option."
        if e_date < s_date:
            return [], "End date cannot be before start date."
        rows.append({
            'id': raw_id or None,
            'start_date': s_date,
            'end_date': e_date,
            'title': _format_date_range_label(s_date, e_date),
        })
    return rows, None


def _parse_place_rows(request):
    """Parses structured location rows (optional place_opt_id[], place_title[])."""
    opt_ids = request.POST.getlist('place_opt_id')
    titles = request.POST.getlist('place_title')
    rows = []
    for idx, raw_t in enumerate(titles):
        cleaned = raw_t.strip()[:200]
        if not cleaned:
            continue
        raw_id = (opt_ids[idx] if idx < len(opt_ids) else '').strip()
        rows.append({
            'id': raw_id or None,
            'title': cleaned,
        })
    return rows


def _parse_flexibility_options(request):
    """
    Parses start/end day-of-week pairs (flex_start[], flex_end[]) into deduplicated option dicts.
    """
    starts = request.POST.getlist('flex_start')
    ends = request.POST.getlist('flex_end')
    count = max(len(starts), len(ends))
    options = []
    seen = set()
    for idx in range(count):
        raw_s = (starts[idx] if idx < len(starts) else '').strip()
        raw_e = (ends[idx] if idx < len(ends) else '').strip()
        if not raw_s and not raw_e:
            continue
        norm_s = DAY_NORMALIZE_MAP.get(raw_s.lower())
        norm_e = DAY_NORMALIZE_MAP.get(raw_e.lower())
        if not norm_s or not norm_e:
            return [], "Please select valid start and end days of the week for flexibility options."
        label = f"{norm_s} – {norm_e}"
        if label not in seen:
            seen.add(label)
            options.append({'start': norm_s, 'end': norm_e, 'label': label})
    return options, None


def _parse_transport_time_options(request):
    """
    Parses max transport time mode ('STANDARD' or 'CUSTOM') and option labels.
    """
    mode = request.POST.get('transport_time_mode', 'STANDARD').strip().upper()
    if mode not in ('STANDARD', 'CUSTOM'):
        mode = 'STANDARD'
    if mode == 'STANDARD':
        return 'STANDARD', list(STANDARD_TRANSPORT_TIME_OPTIONS), None

    raw_custom = request.POST.getlist('custom_transport_options')
    options = []
    seen = set()
    for item in raw_custom:
        cleaned = item.strip()[:80]
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            options.append(cleaned)
    if not options:
        return 'CUSTOM', [], "Please add at least one custom max transport time option, or select Standard Options."
    return 'CUSTOM', options, None


def _next_anonymous_name(ptrip: PotentialTrip, poll: TripPoll = None) -> str:
    qs = poll.participants.all() if poll else ptrip.participants.filter(poll__isnull=True)
    anon_count = qs.filter(display_name__startswith='Anonymous').count()
    return 'Anonymous' if anon_count == 0 else f"Anonymous #{anon_count + 1}"


def _resolve_public_poll(share_token: str):
    """
    Resolves a public /plan/<share_token>/ URL.
    Checks TripPoll first (specific poll under a PotentialTrip), then falls back to
    legacy PotentialTrip.share_token.
    Returns (ptrip, poll_or_none).
    """
    poll = (
        TripPoll.objects
        .select_related(
            'potential_trip__created_by',
            'potential_trip__locked_date_option',
            'potential_trip__locked_place_option',
            'potential_trip__converted_trip',
        )
        .filter(share_token=share_token)
        .first()
    )
    if poll:
        return poll.potential_trip, poll

    ptrip = get_object_or_404(
        PotentialTrip.objects.select_related(
            'created_by', 'locked_date_option', 'locked_place_option', 'converted_trip'
        ),
        share_token=share_token
    )
    return ptrip, None


# ==========================================
# Parsing & Cookie Helpers
# ==========================================

def _parse_decimal(raw_value):
    """Parses optional currency/decimal input safely; returns (Decimal|None, error_msg|None)."""
    if raw_value is None:
        return None, None
    cleaned = str(raw_value).strip().replace('$', '').replace(',', '')
    if not cleaned:
        return None, None
    try:
        val = Decimal(cleaned).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        return None, f"Invalid amount '{raw_value}'. Please enter a numeric dollar amount."
    if val < 0:
        return None, "Cost amounts cannot be negative."
    return val, None


MAX_URL_LENGTH = 2048


def _parse_link(raw_value):
    """Validates optional URL input length safely; returns (str|None, error_msg|None)."""
    if raw_value is None:
        return None, None
    cleaned = str(raw_value).strip()
    if not cleaned:
        return None, None
    if len(cleaned) > MAX_URL_LENGTH:
        return None, f"Link URL is too long (maximum {MAX_URL_LENGTH} characters). Please shorten or trim extra query parameters."
    return cleaned, None


def _poll_cookie_name(target_id) -> str:
    return f"sonderring_poll_{str(target_id).replace('-', '')}"


def _poll_cookie_salt(target_id) -> str:
    return f"sonderring.poll.participant.{target_id}"


def _get_guest_participant(request, ptrip: PotentialTrip, current_user=None, poll: TripPoll = None):
    """
    Resolves the active PollParticipant for a visitor on a specific TripPoll (or legacy PotentialTrip):
    1. Logged-in Sonderring UserProfile (if they already participated on this poll)
    2. Explicit ?edit=<edit_token> query parameter
    3. Signed HttpOnly cookie for this poll
    """
    base_qs = (
        PollParticipant.objects.filter(potential_trip=ptrip, poll=poll)
        if poll is not None
        else PollParticipant.objects.filter(potential_trip=ptrip, poll__isnull=True)
    )
    cookie_target_id = poll.id if poll is not None else ptrip.id

    if current_user:
        existing = base_qs.filter(user=current_user).first()
        if existing:
            return existing

    edit_param = request.GET.get('edit', '').strip()
    if edit_param:
        part = base_qs.filter(edit_token=edit_param).first()
        if part:
            return part

    cookie_name = _poll_cookie_name(cookie_target_id)
    if cookie_name in request.COOKIES:
        try:
            token = request.get_signed_cookie(cookie_name, salt=_poll_cookie_salt(cookie_target_id))
            part = base_qs.filter(edit_token=token).first()
            if part:
                return part
        except (BadSignature, KeyError):
            pass

    return None


def _attach_participant_cookie(response, ptrip: PotentialTrip, participant: PollParticipant, poll: TripPoll = None):
    cookie_target_id = poll.id if poll is not None else ptrip.id
    response.set_signed_cookie(
        _poll_cookie_name(cookie_target_id),
        participant.edit_token,
        salt=_poll_cookie_salt(cookie_target_id),
        max_age=60 * 60 * 24 * 60,  # 60 days
        httponly=True,
        samesite='Lax',
        secure=not settings.DEBUG,
    )
    return response


def _get_or_create_organizer_participant(ptrip: PotentialTrip, user, poll: TripPoll = None):
    if poll is not None:
        participant, _ = PollParticipant.objects.get_or_create(
            potential_trip=ptrip,
            poll=poll,
            user=user,
            defaults={
                'display_name': user.full_name or user.handle,
                'email': user.email,
            }
        )
    else:
        participant, _ = PollParticipant.objects.get_or_create(
            potential_trip=ptrip,
            poll__isnull=True,
            user=user,
            defaults={
                'display_name': user.full_name or user.handle,
                'email': user.email,
            }
        )
    return participant


def _format_currency(amount, currency='USD'):
    if amount is None:
        return ''
    symbol = '$' if (currency or 'USD').upper() == 'USD' else f"{currency} "
    if amount == amount.to_integral_value():
        return f"{symbol}{int(amount):,}"
    return f"{symbol}{amount:,.2f}"


# ==========================================
# Consensus & Context Builder
# ==========================================

def _enrich_option(option: PollOption, participant_vote_map: dict, ptrip: PotentialTrip, total_participants: int):
    votes = list(option.votes.all())
    comments = list(option.comments.all())

    voters_by_value = {}
    for v in votes:
        voters_by_value.setdefault(v.value, []).append(v.participant.display_name)

    counts = {k: len(v) for k, v in voters_by_value.items()}
    my_votes = participant_vote_map.get(option.id, [])
    my_vote = my_votes[0] if my_votes else None

    # Show formatted date range cleanly alongside optional title
    formatted_dates = option.formatted_dates
    has_custom_title = bool(option.title and option.title != formatted_dates)

    info = {
        'obj': option,
        'id': option.id,
        'section': option.section,
        'title': option.title,
        'has_custom_title': has_custom_title,
        'subtitle': option.subtitle,
        'item_subtype': option.item_subtype,
        'start_date': option.start_date,
        'end_date': option.end_date,
        'formatted_dates': formatted_dates,
        'location': option.location,
        'link': option.link,
        'cost_per_night': option.cost_per_night,
        'cost_per_night_fmt': _format_currency(option.cost_per_night, option.currency),
        'total_cost': option.total_cost,
        'total_cost_fmt': _format_currency(option.total_cost, option.currency),
        'currency': option.currency,
        'additional_notes': option.additional_notes,
        'added_by_label': option.added_by_label,
        'comments': comments,
        'comment_count': len(comments),
        'voters_by_value': voters_by_value,
        'vote_count': len(votes),
        'my_vote': my_vote,
        'my_votes': my_votes,
        'is_locked': (
            (option.section == 'DATE' and ptrip.locked_date_option_id == option.id) or
            (option.section == 'PLACE' and ptrip.locked_place_option_id == option.id)
        ),
        'is_best_fit': False,
        'zero_veto': False,
        'score': 0,
    }

    if option.section == 'DATE':
        works = counts.get('WORKS', 0)
        maybe = counts.get('MAYBE', 0)
        cant = counts.get('CANT', 0)
        info.update({
            'works_count': works,
            'maybe_count': maybe,
            'cant_count': cant,
            'positive_count': works,
            'veto_count': cant,
            'zero_veto': (cant == 0 and works > 0),
            'score': works * 2 + maybe - cant * 10,
            'works_pct': int(round((works / total_participants) * 100)) if total_participants else 0,
            'maybe_pct': int(round((maybe / total_participants) * 100)) if total_participants else 0,
            'cant_pct': int(round((cant / total_participants) * 100)) if total_participants else 0,
        })
    elif option.section == 'PLACE':
        love = counts.get('LOVE', 0)
        interested = counts.get('INTERESTED', 0)
        maybe = counts.get('MAYBE', 0)
        passed = counts.get('PASS', 0)
        positive_participants = {
            v.participant_id for v in votes if v.value in ('LOVE', 'INTERESTED')
        }
        positive = len(positive_participants)
        info.update({
            'love_count': love,
            'interested_count': interested,
            'maybe_count': maybe,
            'pass_count': passed,
            'positive_count': positive,
            'veto_count': passed,
            'zero_veto': (passed == 0 and positive > 0),
            'score': love * 3 + interested * 2 + maybe - passed * 8,
            'positive_pct': int(round((positive / total_participants) * 100)) if total_participants else 0,
        })
    else:
        up = counts.get('UP', 0)
        down = counts.get('DOWN', 0)
        info.update({
            'up_count': up,
            'down_count': down,
            'net_score': up - down,
            'positive_count': up,
            'veto_count': down,
            'zero_veto': (down == 0 and up > 0),
            'score': up - down,
        })

    return info


def _build_poll_context(ptrip: PotentialTrip, active_participant=None, poll: TripPoll = None):
    poll_obj = poll if poll is not None else ptrip

    if poll is not None:
        participants = list(poll.participants.select_related('user').all())
        owned_opts = list(
            poll.poll_options
            .select_related('added_by_user', 'added_by_participant')
            .prefetch_related('votes__participant', 'comments')
            .all()
        )
        selected_opts = list(
            poll.selected_options
            .select_related('added_by_user', 'added_by_participant')
            .prefetch_related('votes__participant', 'comments')
            .all()
        )
        # Merge preserving order & uniqueness
        seen_ids = set()
        options = []
        for o in owned_opts + selected_opts:
            if o.id not in seen_ids:
                seen_ids.add(o.id)
                options.append(o)
        general_comments = list(
            poll.comments.filter(option__isnull=True).select_related('participant', 'author_user')
        )
    else:
        participants = list(ptrip.participants.filter(poll__isnull=True).select_related('user').all())
        options = list(
            ptrip.options
            .filter(poll__isnull=True)
            .select_related('added_by_user', 'added_by_participant')
            .prefetch_related('votes__participant', 'comments')
            .all()
        )
        general_comments = list(
            ptrip.comments.filter(poll__isnull=True, option__isnull=True).select_related('participant', 'author_user')
        )

    participant_vote_map = {}
    if active_participant:
        for opt in options:
            for v in opt.votes.all():
                if v.participant_id == active_participant.id:
                    participant_vote_map.setdefault(opt.id, []).append(v.value)

    total_participants = len(participants)
    grouped = {k: [] for k in SECTION_META.keys()}
    for opt in options:
        if opt.section in grouped:
            grouped[opt.section].append(_enrich_option(opt, participant_vote_map, ptrip, total_participants))

    # Flag best-fit winner in Dates, Places, and each Dimension (when votes exist)
    for sec_key, items in grouped.items():
        voted_items = [i for i in items if i['vote_count'] > 0]
        if not voted_items:
            continue
        zero_veto_items = [i for i in voted_items if i['zero_veto']]
        pool = zero_veto_items if zero_veto_items else voted_items
        best = max(pool, key=lambda x: (x['score'], x['positive_count'], -x['veto_count']))
        if best['positive_count'] > 0:
            best['is_best_fit'] = True

    # Build who-voted-what matrix rows for Dates (single value) & Places (multi-checkbox list)
    date_vote_lookup = {}
    place_vote_lookup = {}
    for opt in options:
        for v in opt.votes.all():
            if opt.section == 'DATE':
                date_vote_lookup[(v.participant_id, opt.id)] = v.value
            elif opt.section == 'PLACE':
                place_vote_lookup.setdefault((v.participant_id, opt.id), []).append(v.value)

    date_matrix_rows = []
    for p in participants:
        date_matrix_rows.append({
            'participant': p,
            'cells': [date_vote_lookup.get((p.id, o['id']), '') for o in grouped['DATE']],
        })

    place_matrix_rows = []
    for p in participants:
        place_matrix_rows.append({
            'participant': p,
            'cells': [place_vote_lookup.get((p.id, o['id']), []) for o in grouped['PLACE']],
        })

    # Flexibility & Max Transport Time options + tallies
    flexibility_options = poll_obj.flexibility_options or []
    flexibility_labels = [
        item.get('label') if isinstance(item, dict) else str(item)
        for item in flexibility_options
        if (item.get('label') if isinstance(item, dict) else str(item))
    ]
    transport_options = poll_obj.transport_time_options or list(STANDARD_TRANSPORT_TIME_OPTIONS)

    flexibility_counts = Counter()
    for p in participants:
        sels = p.flexibility_selections if isinstance(p.flexibility_selections, list) and p.flexibility_selections else (
            [p.preferred_length] if p.preferred_length else []
        )
        for s in sels:
            flexibility_counts[s] += 1

    travel_counts = Counter(p.travel_time_tolerance for p in participants if p.travel_time_tolerance)

    my_flexibility_selections = []
    if active_participant:
        if isinstance(active_participant.flexibility_selections, list) and active_participant.flexibility_selections:
            my_flexibility_selections = list(active_participant.flexibility_selections)
        elif active_participant.preferred_length:
            my_flexibility_selections = [active_participant.preferred_length]

    dimension_sections = []
    for dim_key in DIMENSION_ORDER:
        meta = SECTION_META[dim_key]
        dim_opts = sorted(
            grouped[dim_key],
            key=lambda x: (-x['score'], -x['positive_count'], x['obj'].created_at)
        )
        is_enabled = bool(dim_opts) if poll is not None else ptrip.is_section_enabled(dim_key)
        dimension_sections.append({
            **meta,
            'enabled': is_enabled,
            'options': dim_opts,
        })

    # Suggest default title/location/dates for TripSpace Conversion modal
    all_dates = grouped['DATE']
    all_places = grouped['PLACE']
    best_date = next((o for o in all_dates if o['is_locked']), None) or next((o for o in all_dates if o['is_best_fit']), None) or (all_dates[0] if all_dates else None)
    best_place = next((o for o in all_places if o['is_locked']), None) or next((o for o in all_places if o['is_best_fit']), None) or (all_places[0] if all_places else None)

    convertible_options = []
    for dim_key in DIMENSION_ORDER:
        for opt_info in sorted(grouped[dim_key], key=lambda x: (-x['score'], -x['positive_count'])):
            convertible_options.append({
                **opt_info,
                'section_meta': SECTION_META[dim_key],
            })

    registered_participants = [p for p in ptrip.participants.select_related('user').all() if p.user_id and p.user_id != ptrip.created_by_id]
    # Deduplicate registered_participants by user_id
    dedup_reg = []
    seen_reg_uids = set()
    for rp in registered_participants:
        if rp.user_id not in seen_reg_uids:
            seen_reg_uids.add(rp.user_id)
            dedup_reg.append(rp)

    return {
        'ptrip': ptrip,
        'poll': poll,
        'poll_obj': poll_obj,
        'participants': participants,
        'participant_count': total_participants,
        'date_options': grouped['DATE'],
        'place_options': grouped['PLACE'],
        'dimension_sections': dimension_sections,
        'enabled_dimension_sections': [d for d in dimension_sections if d['enabled']],
        'general_comments': general_comments,
        'date_matrix_rows': date_matrix_rows,
        'place_matrix_rows': place_matrix_rows,
        'flexibility_options': flexibility_options,
        'flexibility_labels': flexibility_labels,
        'my_flexibility_selections': my_flexibility_selections,
        'length_summary': flexibility_counts.most_common(),
        'travel_summary': travel_counts.most_common(),
        'length_choices': flexibility_labels or LENGTH_CHOICES,
        'travel_time_choices': transport_options,
        'standard_transport_options': STANDARD_TRANSPORT_TIME_OPTIONS,
        'days_of_week': DAYS_OF_WEEK,
        'section_meta': SECTION_META,
        'cost_per_night_fmt': _format_currency(ptrip.cost_per_night, ptrip.currency),
        'total_cost_fmt': _format_currency(ptrip.total_cost, ptrip.currency),
        'best_date': best_date,
        'best_place': best_place,
        'convertible_options': convertible_options,
        'registered_participants': dedup_reg,
        'now_year': timezone.now().year,
    }


# ==========================================
# Organizer Views (Authenticated)
# ==========================================

def potential_trips_list_view(request):
    """Lists all Potential Trips created by the logged-in user."""
    current_user = get_current_user(request)
    if not current_user:
        login_url = reverse('core:login')
        return redirect(f"{login_url}?next={request.path}")

    all_ptrips = (
        PotentialTrip.objects
        .filter(created_by=current_user)
        .select_related('locked_date_option', 'locked_place_option', 'converted_trip')
        .prefetch_related('participants', 'options', 'polls')
        .order_by('-updated_at')
    )

    active_ptrips = [p for p in all_ptrips if p.status in ('POLLING', 'DATES_LOCKED')]
    past_ptrips = [p for p in all_ptrips if p.status in ('CONVERTED', 'ARCHIVED')]

    return render(request, 'potential_trips_list.html', {
        'current_user': current_user,
        'all_users': get_demo_users(),
        'active_ptrips': active_ptrips,
        'past_ptrips': past_ptrips,
    })


@require_POST
def create_potential_trip_view(request):
    """
    Creates a new PotentialTrip without requiring a poll.
    Requires only a name (title), with optional date range (start_date/end_date), place (location), and description.
    Also remains backward-compatible if legacy poll parameters are submitted directly.
    """
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    title = request.POST.get('title', '').strip()
    if not title:
        messages.error(request, "Please give your Potential Trip a name.")
        return redirect('core:potential_trips_list')

    trip_start_date = parse_date(request.POST.get('start_date', '').strip()) if request.POST.get('start_date') else None
    trip_end_date = parse_date(request.POST.get('end_date', '').strip()) if request.POST.get('end_date') else None
    if trip_start_date and trip_end_date and trip_end_date < trip_start_date:
        messages.error(request, "End date cannot be before start date.")
        return redirect('core:potential_trips_list')

    cost_per_night, err1 = _parse_decimal(request.POST.get('cost_per_night'))
    total_cost, err2 = _parse_decimal(request.POST.get('total_cost'))
    if err1 or err2:
        messages.error(request, err1 or err2)
        return redirect('core:potential_trips_list')

    # Legacy inline poll fields (only active if explicitly submitted)
    enable_dates = ('enable_dates' in request.POST)
    enable_places = ('enable_places' in request.POST)
    enable_flexibility = ('enable_flexibility' in request.POST)
    enable_transport_time = ('enable_transport_time' in request.POST)
    enable_constraints = ('enable_constraints' in request.POST)

    parsed_dates, date_err = _parse_date_rows(request)
    if date_err:
        messages.error(request, date_err)
        return redirect('core:potential_trips_list')

    flexibility_options = []
    if enable_flexibility:
        flexibility_options, flex_err = _parse_flexibility_options(request)
        if flex_err:
            messages.error(request, flex_err)
            return redirect('core:potential_trips_list')
        if len(flexibility_options) < 2:
            messages.error(request, "Please add at least 2 flexibility options (start and end day of week) to include Flexibility in the poll.")
            return redirect('core:potential_trips_list')

    transport_time_mode = 'STANDARD'
    transport_time_options = []
    if enable_transport_time:
        transport_time_mode, transport_time_options, tt_err = _parse_transport_time_options(request)
        if tt_err:
            messages.error(request, tt_err)
            return redirect('core:potential_trips_list')

    with transaction.atomic():
        ptrip = PotentialTrip.objects.create(
            title=title[:150],
            location=request.POST.get('location', '').strip()[:255] or None,
            start_date=trip_start_date,
            end_date=trip_end_date,
            description=request.POST.get('description', '').strip() or None,
            cost_per_night=cost_per_night,
            total_cost=total_cost,
            currency=request.POST.get('currency', 'USD').strip()[:3] or 'USD',
            additional_notes=request.POST.get('additional_notes', '').strip() or None,
            created_by=current_user,
            enable_dates=enable_dates,
            enable_places=enable_places,
            enable_flexibility=enable_flexibility,
            flexibility_options=flexibility_options,
            enable_transport_time=enable_transport_time,
            transport_time_mode=transport_time_mode,
            transport_time_options=transport_time_options,
            enable_constraints=enable_constraints,
            enable_stay=('enable_stay' in request.POST),
            enable_move=('enable_move' in request.POST),
            enable_taste=('enable_taste' in request.POST),
            enable_play=('enable_play' in request.POST),
            allow_guest_options=('allow_guest_options' in request.POST) if 'allow_guest_options' in request.POST else True,
            show_voter_names=('show_voter_names' in request.POST) if 'show_voter_names' in request.POST else True,
        )

        for drow in parsed_dates:
            PollOption.objects.create(
                potential_trip=ptrip,
                section='DATE',
                title=drow['title'],
                start_date=drow['start_date'],
                end_date=drow['end_date'],
                added_by_user=current_user,
            )

        for raw_pt in request.POST.getlist('place_title'):
            label = raw_pt.strip()
            if label:
                PollOption.objects.create(
                    potential_trip=ptrip,
                    section='PLACE',
                    title=label[:150],
                    added_by_user=current_user,
                )

        raw_places = request.POST.get('initial_places', '')
        for line in raw_places.splitlines():
            label = line.strip()
            if label:
                PollOption.objects.create(
                    potential_trip=ptrip,
                    section='PLACE',
                    title=label[:150],
                    added_by_user=current_user,
                )

    messages.success(request, f"Potential Trip '{ptrip.title}' created!")
    return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)


@require_POST
def create_trip_poll_view(request, ptrip_id):
    """
    Creates a specific shareable TripPoll inside an existing PotentialTrip.
    Allows selecting existing ideas (Stay, Move, Taste, Play) added to the PotentialTrip
    and/or adding Availability, Flexibility (min 2), Max Transport Time, and Locations.
    """
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can create a poll for this Potential Trip.")

    poll_title = request.POST.get('title', '').strip() or f"{ptrip.title} Poll"
    poll_desc = request.POST.get('description', '').strip() or None

    enable_dates = ('enable_dates' in request.POST)
    enable_flexibility = ('enable_flexibility' in request.POST)
    enable_transport_time = ('enable_transport_time' in request.POST)
    enable_places = ('enable_places' in request.POST)

    parsed_dates, date_err = _parse_date_rows(request)
    if date_err:
        messages.error(request, date_err)
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    flexibility_options = []
    if enable_flexibility:
        flexibility_options, flex_err = _parse_flexibility_options(request)
        if flex_err:
            messages.error(request, flex_err)
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
        if len(flexibility_options) < 2:
            messages.error(request, "Please add at least 2 flexibility options (start and end day of week) to include Flexibility.")
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    transport_time_mode = 'STANDARD'
    transport_time_options = []
    if enable_transport_time:
        transport_time_mode, transport_time_options, tt_err = _parse_transport_time_options(request)
        if tt_err:
            messages.error(request, tt_err)
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    place_labels = [p.strip()[:150] for p in request.POST.getlist('place_title') if p.strip()]

    # Selected ideas from the PotentialTrip (Stay, Move, Taste, Play)
    selected_ids = request.POST.getlist('selected_option_ids')
    selected_opts = list(
        ptrip.options.filter(id__in=selected_ids, section__in=DIMENSION_ORDER)
    ) if selected_ids else []

    if not (enable_dates or enable_flexibility or enable_transport_time or enable_places or selected_opts):
        messages.error(request, "Please include at least one section or select at least one idea for your poll.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    with transaction.atomic():
        poll = TripPoll.objects.create(
            potential_trip=ptrip,
            title=poll_title[:150],
            description=poll_desc,
            enable_dates=enable_dates,
            enable_flexibility=enable_flexibility,
            flexibility_options=flexibility_options,
            enable_transport_time=enable_transport_time,
            transport_time_mode=transport_time_mode,
            transport_time_options=transport_time_options,
            enable_places=enable_places,
            allow_guest_options=('allow_guest_options' in request.POST),
            show_voter_names=('show_voter_names' in request.POST),
            created_by=current_user,
        )

        if selected_opts:
            poll.selected_options.set(selected_opts)

        if enable_dates:
            for drow in parsed_dates:
                PollOption.objects.create(
                    potential_trip=ptrip,
                    poll=poll,
                    section='DATE',
                    title=drow['title'],
                    start_date=drow['start_date'],
                    end_date=drow['end_date'],
                    added_by_user=current_user,
                )

        if enable_places:
            for lbl in place_labels:
                PollOption.objects.create(
                    potential_trip=ptrip,
                    poll=poll,
                    section='PLACE',
                    title=lbl,
                    added_by_user=current_user,
                )

    messages.success(request, f"Poll '{poll.title}' created! Copy its shareable link below.")
    return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}#poll-{poll.id}")


def _sync_poll_date_and_place_options(ptrip: PotentialTrip, poll, current_user, enable_dates, parsed_dates, enable_places, parsed_places):
    """
    Syncs DATE and PLACE PollOption rows for either a TripPoll (poll != None) or a legacy poll (poll is None).
    Updates kept options in-place to preserve existing votes and locked references; creates new ones; deletes removed ones.
    """
    base_qs = poll.poll_options.all() if poll is not None else ptrip.options.filter(poll__isnull=True)

    if enable_dates:
        existing_dates = {str(o.id): o for o in base_qs.filter(section='DATE')}
        kept_date_ids = set()
        for drow in parsed_dates:
            rid = drow.get('id')
            if rid and rid in existing_dates:
                opt = existing_dates[rid]
                opt.start_date = drow['start_date']
                opt.end_date = drow['end_date']
                opt.title = drow['title']
                opt.save(update_fields=['start_date', 'end_date', 'title'])
                kept_date_ids.add(rid)
            else:
                PollOption.objects.create(
                    potential_trip=ptrip,
                    poll=poll,
                    section='DATE',
                    title=drow['title'],
                    start_date=drow['start_date'],
                    end_date=drow['end_date'],
                    added_by_user=current_user,
                )
        for eid, opt in existing_dates.items():
            if eid not in kept_date_ids:
                if ptrip.locked_date_option_id == opt.id:
                    ptrip.locked_date_option = None
                    ptrip.save(update_fields=['locked_date_option'])
                opt.delete()

    if enable_places:
        existing_places = {str(o.id): o for o in base_qs.filter(section='PLACE')}
        kept_place_ids = set()
        for prow in parsed_places:
            rid = prow.get('id')
            if rid and rid in existing_places:
                opt = existing_places[rid]
                opt.title = prow['title']
                opt.save(update_fields=['title'])
                kept_place_ids.add(rid)
            else:
                PollOption.objects.create(
                    potential_trip=ptrip,
                    poll=poll,
                    section='PLACE',
                    title=prow['title'],
                    added_by_user=current_user,
                )
        for eid, opt in existing_places.items():
            if eid not in kept_place_ids:
                if ptrip.locked_place_option_id == opt.id:
                    ptrip.locked_place_option = None
                    ptrip.save(update_fields=['locked_place_option'])
                opt.delete()


def _serialize_poll_for_edit(ptrip: PotentialTrip, p_ctx: dict, poll: TripPoll = None) -> str:
    """Returns a JSON string describing a TripPoll or legacy inline poll for pre-filling #editPollModal."""
    poll_obj = poll if poll is not None else ptrip
    is_legacy = poll is None

    flex_list = []
    for item in (poll_obj.flexibility_options or []):
        if isinstance(item, dict) and item.get('start') and item.get('end'):
            flex_list.append({'start': item['start'], 'end': item['end'], 'label': item.get('label', f"{item['start']} – {item['end']}")})
        else:
            raw = str(item)
            parts = [s.strip() for s in raw.replace('–', '-').split('-')]
            if len(parts) == 2:
                flex_list.append({'start': parts[0], 'end': parts[1], 'label': raw})

    date_list = [
        {
            'id': str(o['id']),
            'start_date': o['start_date'].isoformat() if o['start_date'] else '',
            'end_date': o['end_date'].isoformat() if o['end_date'] else '',
        }
        for o in p_ctx['date_options']
    ]
    place_list = [
        {'id': str(o['id']), 'title': o['title']}
        for o in p_ctx['place_options']
    ]
    selected_ids = [str(o.id) for o in poll.selected_options.all()] if poll is not None else []

    payload = {
        'is_legacy': is_legacy,
        'poll_id': str(poll.id) if poll is not None else '',
        'edit_url': (
            reverse('core:edit_legacy_poll', args=[ptrip.id])
            if is_legacy else reverse('core:edit_trip_poll', args=[ptrip.id, poll.id])
        ),
        'delete_url': (
            reverse('core:delete_legacy_poll', args=[ptrip.id])
            if is_legacy else reverse('core:delete_trip_poll', args=[ptrip.id, poll.id])
        ),
        'title': poll_obj.title,
        'description': poll_obj.description or '',
        'enable_dates': bool(poll_obj.enable_dates),
        'date_options': date_list,
        'enable_flexibility': bool(poll_obj.enable_flexibility),
        'flexibility_options': flex_list,
        'enable_transport_time': bool(poll_obj.enable_transport_time or (is_legacy and ptrip.enable_constraints)),
        'transport_time_mode': poll_obj.transport_time_mode or 'STANDARD',
        'transport_time_options': list(poll_obj.transport_time_options or STANDARD_TRANSPORT_TIME_OPTIONS),
        'enable_places': bool(poll_obj.enable_places),
        'place_options': place_list,
        'selected_option_ids': selected_ids,
        'allow_guest_options': bool(poll_obj.allow_guest_options),
        'show_voter_names': bool(poll_obj.show_voter_names),
    }
    return json.dumps(payload).replace('<', '\\u003c').replace('>', '\\u003e')


@require_POST
def edit_trip_poll_view(request, ptrip_id, poll_id):
    """Updates an existing TripPoll's title, description, selected ideas, questions, options, and guest settings."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can edit polls.")

    poll = get_object_or_404(TripPoll, id=poll_id, potential_trip=ptrip)

    poll_title = request.POST.get('title', '').strip()
    if not poll_title:
        messages.error(request, "Poll title is required.")
        return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}#poll-{poll.id}")
    poll_desc = request.POST.get('description', '').strip() or None

    enable_dates = ('enable_dates' in request.POST)
    enable_flexibility = ('enable_flexibility' in request.POST)
    enable_transport_time = ('enable_transport_time' in request.POST)
    enable_places = ('enable_places' in request.POST)

    parsed_dates, date_err = _parse_date_rows(request)
    if enable_dates and date_err:
        messages.error(request, date_err)
        return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}#poll-{poll.id}")

    flexibility_options = []
    if enable_flexibility:
        flexibility_options, flex_err = _parse_flexibility_options(request)
        if flex_err:
            messages.error(request, flex_err)
            return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}#poll-{poll.id}")
        if len(flexibility_options) < 2:
            messages.error(request, "Flexibility requires at least 2 start/end day-of-week options.")
            return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}#poll-{poll.id}")

    transport_time_mode = 'STANDARD'
    transport_time_options = list(STANDARD_TRANSPORT_TIME_OPTIONS)
    if enable_transport_time:
        transport_time_mode, transport_time_options, tt_err = _parse_transport_time_options(request)
        if tt_err:
            messages.error(request, tt_err)
            return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}#poll-{poll.id}")

    parsed_places = _parse_place_rows(request)

    selected_ids = request.POST.getlist('selected_option_ids')
    selected_opts = list(
        ptrip.options.filter(id__in=selected_ids, section__in=DIMENSION_ORDER)
    ) if selected_ids else []

    if not (enable_dates or enable_flexibility or enable_transport_time or enable_places or selected_opts):
        messages.error(request, "Please keep at least one poll section or select at least one trip idea.")
        return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}#poll-{poll.id}")

    with transaction.atomic():
        poll.title = poll_title[:150]
        poll.description = poll_desc
        poll.enable_dates = enable_dates
        poll.enable_flexibility = enable_flexibility
        poll.flexibility_options = flexibility_options if enable_flexibility else poll.flexibility_options
        poll.enable_transport_time = enable_transport_time
        poll.transport_time_mode = transport_time_mode
        poll.transport_time_options = transport_time_options
        poll.enable_places = enable_places
        poll.allow_guest_options = ('allow_guest_options' in request.POST)
        poll.show_voter_names = ('show_voter_names' in request.POST)
        poll.save()

        poll.selected_options.set(selected_opts)
        _sync_poll_date_and_place_options(
            ptrip, poll, current_user, enable_dates, parsed_dates, enable_places, parsed_places
        )

    messages.success(request, f"Updated poll '{poll.title}'.")
    return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}#poll-{poll.id}")


@require_POST
def edit_legacy_poll_view(request, ptrip_id):
    """Updates a legacy inline poll stored directly on PotentialTrip."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can edit polls.")

    enable_dates = ('enable_dates' in request.POST)
    enable_flexibility = ('enable_flexibility' in request.POST)
    enable_transport_time = ('enable_transport_time' in request.POST)
    enable_places = ('enable_places' in request.POST)

    parsed_dates, date_err = _parse_date_rows(request)
    if enable_dates and date_err:
        messages.error(request, date_err)
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    flexibility_options = []
    if enable_flexibility:
        flexibility_options, flex_err = _parse_flexibility_options(request)
        if flex_err:
            messages.error(request, flex_err)
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
        if len(flexibility_options) < 2:
            messages.error(request, "Flexibility requires at least 2 start/end day-of-week options.")
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    transport_time_mode = 'STANDARD'
    transport_time_options = list(STANDARD_TRANSPORT_TIME_OPTIONS)
    if enable_transport_time:
        transport_time_mode, transport_time_options, tt_err = _parse_transport_time_options(request)
        if tt_err:
            messages.error(request, tt_err)
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    parsed_places = _parse_place_rows(request)

    with transaction.atomic():
        ptrip.enable_dates = enable_dates
        ptrip.enable_flexibility = enable_flexibility
        if enable_flexibility:
            ptrip.flexibility_options = flexibility_options
        ptrip.enable_transport_time = enable_transport_time
        ptrip.enable_constraints = False
        ptrip.transport_time_mode = transport_time_mode
        ptrip.transport_time_options = transport_time_options
        ptrip.enable_places = enable_places
        ptrip.allow_guest_options = ('allow_guest_options' in request.POST)
        ptrip.show_voter_names = ('show_voter_names' in request.POST)
        ptrip.save()

        _sync_poll_date_and_place_options(
            ptrip, None, current_user, enable_dates, parsed_dates, enable_places, parsed_places
        )

    messages.success(request, "Poll updated.")
    return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)


@require_POST
def delete_legacy_poll_view(request, ptrip_id):
    """Deletes legacy inline poll questions/responses on a PotentialTrip while keeping the trip and its ideas intact."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can delete polls.")

    with transaction.atomic():
        if ptrip.locked_date_option and ptrip.locked_date_option.poll_id is None:
            ptrip.locked_date_option = None
        if ptrip.locked_place_option and ptrip.locked_place_option.poll_id is None:
            ptrip.locked_place_option = None
        ptrip.enable_dates = False
        ptrip.enable_places = False
        ptrip.enable_flexibility = False
        ptrip.enable_transport_time = False
        ptrip.enable_constraints = False
        ptrip.flexibility_options = []
        ptrip.save()

        ptrip.options.filter(poll__isnull=True, section__in=['DATE', 'PLACE']).delete()
        ptrip.participants.filter(poll__isnull=True).delete()
        ptrip.comments.filter(poll__isnull=True, option__isnull=True).delete()

    messages.success(request, "Poll deleted. Your Potential Trip and saved ideas were kept intact.")
    return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)


@require_POST
def toggle_trip_poll_status_view(request, ptrip_id, poll_id):
    """Opens or closes a specific TripPoll."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can update polls.")

    poll = get_object_or_404(TripPoll, id=poll_id, potential_trip=ptrip)
    poll.is_active = not poll.is_active
    poll.save(update_fields=['is_active', 'updated_at'])
    messages.success(request, f"Poll '{poll.title}' {'reopened' if poll.is_active else 'closed'}.")
    return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}#poll-{poll.id}")


@require_POST
def delete_trip_poll_view(request, ptrip_id, poll_id):
    """Deletes a specific TripPoll (keeps shared PotentialTrip dimension ideas intact)."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can delete polls.")

    poll = get_object_or_404(TripPoll, id=poll_id, potential_trip=ptrip)
    title = poll.title
    poll.delete()
    messages.success(request, f"Removed poll '{title}'.")
    return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)


def potential_trip_workspace_view(request, ptrip_id):
    """
    Main Potential Trip page:
    - Shows trip name + optional date, place, description
    - Vertically displays ONLY the Sonderring dimensions (Stay, Move, Taste, Play) that have ideas added
    - If no dimension ideas have been added, shows only the 'Add ideas' dropdown button
    - Lists specific polls created for this Potential Trip (with Create Poll button to pick ideas & questions)
    """
    current_user = get_current_user(request)
    if not current_user:
        login_url = reverse('core:login')
        return redirect(f"{login_url}?next={request.path}")

    ptrip = get_object_or_404(
        PotentialTrip.objects.select_related('created_by', 'locked_date_option', 'locked_place_option', 'converted_trip'),
        id=ptrip_id
    )
    if ptrip.created_by_id != current_user.id:
        messages.error(request, "You do not have permission to manage this Potential Trip.")
        return redirect('core:potential_trips_list')

    organizer_participant = PollParticipant.objects.filter(potential_trip=ptrip, poll__isnull=True, user=current_user).first()
    ctx = _build_poll_context(ptrip, active_participant=organizer_participant, poll=None)
    public_poll_url = request.build_absolute_uri(reverse('core:public_poll', args=[ptrip.share_token]))

    # Build vertical idea sections (ONLY dimensions that actually have added ideas!)
    all_dim_options = list(
        ptrip.options
        .filter(section__in=DIMENSION_ORDER)
        .select_related('added_by_user', 'added_by_participant')
        .prefetch_related('votes__participant', 'comments', 'included_in_polls')
        .order_by('created_at')
    )
    dim_grouped = {k: [] for k in DIMENSION_ORDER}
    total_all_participants = ptrip.participants.count()
    for opt in all_dim_options:
        enriched = _enrich_option(opt, {}, ptrip, total_all_participants)
        enriched['poll_titles'] = [p.title for p in opt.included_in_polls.all()]
        dim_grouped[opt.section].append(enriched)

    idea_sections = []
    all_ideas = []
    for dim_key in DIMENSION_ORDER:
        items = sorted(dim_grouped[dim_key], key=lambda x: (-x['score'], -x['positive_count'], x['obj'].created_at))
        if items:
            idea_sections.append({
                **SECTION_META[dim_key],
                'options': items,
            })
            for item in items:
                all_ideas.append({**item, 'section_meta': SECTION_META[dim_key]})

    # Build specific TripPolls for this PotentialTrip
    polls_data = []
    for p in ptrip.polls.prefetch_related('selected_options').all():
        p_ctx = _build_poll_context(ptrip, active_participant=None, poll=p)
        p_ctx['public_url'] = request.build_absolute_uri(reverse('core:public_poll', args=[p.share_token]))
        p_ctx['edit_payload_json'] = _serialize_poll_for_edit(ptrip, p_ctx, poll=p)
        polls_data.append(p_ctx)

    # Detect whether this PotentialTrip has legacy inline poll data (from before TripPoll)
    has_legacy_poll_data = bool(
        ctx['date_options'] or ctx['place_options'] or ptrip.enable_flexibility or ptrip.enable_transport_time or ptrip.enable_constraints
    )
    legacy_poll_edit_json = _serialize_poll_for_edit(ptrip, ctx, poll=None) if has_legacy_poll_data else ''

    # Also update convertible_options so ALL dimension ideas across the PotentialTrip are available for TripSpace conversion
    ctx['convertible_options'] = all_ideas

    ctx.update({
        'current_user': current_user,
        'all_users': get_demo_users(),
        'public_poll_url': public_poll_url,
        'organizer_participant': organizer_participant,
        'idea_sections': idea_sections,
        'all_ideas': all_ideas,
        'has_any_ideas': len(all_ideas) > 0,
        'polls_data': polls_data,
        'has_polls': len(polls_data) > 0,
        'has_legacy_poll_data': has_legacy_poll_data,
        'legacy_poll_edit_json': legacy_poll_edit_json,
    })
    return render(request, 'potential_trip_workspace.html', ctx)


@require_POST
def edit_potential_trip_view(request, ptrip_id):
    """Updates PotentialTrip name, optional date/place/description, and settings."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can edit this Potential Trip.")

    title = request.POST.get('title', '').strip()
    if not title:
        messages.error(request, "Trip name is required.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    if 'start_date' in request.POST or 'end_date' in request.POST:
        s_date = parse_date(request.POST.get('start_date', '').strip()) if request.POST.get('start_date') else None
        e_date = parse_date(request.POST.get('end_date', '').strip()) if request.POST.get('end_date') else None
        if s_date and e_date and e_date < s_date:
            messages.error(request, "End date cannot be before start date.")
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
        ptrip.start_date = s_date
        ptrip.end_date = e_date

    if 'location' in request.POST:
        ptrip.location = request.POST.get('location', '').strip()[:255] or None

    if 'cost_per_night' in request.POST:
        cost_per_night, err1 = _parse_decimal(request.POST.get('cost_per_night'))
        if err1:
            messages.error(request, err1)
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
        ptrip.cost_per_night = cost_per_night

    if 'total_cost' in request.POST:
        total_cost, err2 = _parse_decimal(request.POST.get('total_cost'))
        if err2:
            messages.error(request, err2)
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
        ptrip.total_cost = total_cost

    # Optional Flexibility settings update (legacy poll)
    if 'flexibility_section_present' in request.POST:
        enable_flex = ('enable_flexibility' in request.POST)
        if enable_flex:
            flex_opts, flex_err = _parse_flexibility_options(request)
            if flex_err:
                messages.error(request, flex_err)
                return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
            if len(flex_opts) < 2:
                messages.error(request, "Flexibility requires at least 2 start/end day-of-week options.")
                return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
            ptrip.enable_flexibility = True
            ptrip.flexibility_options = flex_opts
        else:
            ptrip.enable_flexibility = False

    # Optional Max Transport Time settings update (legacy poll)
    if 'transport_section_present' in request.POST:
        enable_tt = ('enable_transport_time' in request.POST)
        if enable_tt:
            tt_mode, tt_opts, tt_err = _parse_transport_time_options(request)
            if tt_err:
                messages.error(request, tt_err)
                return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
            ptrip.enable_transport_time = True
            ptrip.transport_time_mode = tt_mode
            ptrip.transport_time_options = tt_opts
        else:
            ptrip.enable_transport_time = False

    ptrip.title = title[:150]
    ptrip.description = request.POST.get('description', '').strip() or None
    if 'currency' in request.POST:
        ptrip.currency = request.POST.get('currency', ptrip.currency or 'USD').strip()[:3] or 'USD'
    if 'additional_notes' in request.POST:
        ptrip.additional_notes = request.POST.get('additional_notes', '').strip() or None
    if 'allow_guest_options' in request.POST or 'flexibility_section_present' in request.POST:
        ptrip.allow_guest_options = ('allow_guest_options' in request.POST)
    if 'show_voter_names' in request.POST or 'flexibility_section_present' in request.POST:
        ptrip.show_voter_names = ('show_voter_names' in request.POST)

    new_status = request.POST.get('status', '').strip()
    if ptrip.status != 'CONVERTED' and new_status in ('POLLING', 'DATES_LOCKED', 'ARCHIVED'):
        ptrip.status = new_status

    ptrip.save()
    messages.success(request, "Potential Trip updated.")
    return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)


@require_POST
def toggle_potential_trip_section_view(request, ptrip_id):
    """Enables or disables a poll section (dates, places, flexibility, transport_time, stay, move, taste, play)."""
    current_user = get_current_user(request)
    if not current_user:
        return JsonResponse({'error': 'Authentication required'}, status=401)

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return JsonResponse({'error': 'Forbidden'}, status=403)

    slug = request.POST.get('section', '').strip().lower()
    field_name = TOGGLE_SLUG_TO_FIELD.get(slug)
    if not field_name:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'error': 'Invalid section'}, status=400)
        messages.error(request, "Invalid poll section.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    explicit = request.POST.get('enabled')
    if explicit in ('1', 'true', 'True', 'on'):
        new_val = True
    elif explicit in ('0', 'false', 'False', 'off'):
        new_val = False
    else:
        new_val = not getattr(ptrip, field_name)

    update_fields = [field_name, 'updated_at']
    if slug == 'flexibility' and new_val and len(ptrip.flexibility_options or []) < 2:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'error': 'Add at least 2 flexibility options in Poll Settings first.'}, status=400)
        messages.error(request, "Add at least 2 flexibility options (start & end day of week) in Poll Settings to enable Flexibility.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    if slug == 'transport_time' and new_val and not ptrip.transport_time_options:
        ptrip.transport_time_mode = 'STANDARD'
        ptrip.transport_time_options = list(STANDARD_TRANSPORT_TIME_OPTIONS)
        update_fields.extend(['transport_time_mode', 'transport_time_options'])

    setattr(ptrip, field_name, new_val)
    ptrip.save(update_fields=update_fields)

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'section': slug, 'enabled': new_val})

    label = slug.replace('_', ' ').title()
    messages.success(request, f"{label} section {'enabled' if new_val else 'hidden'} on this poll.")
    return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)


@require_POST
def add_poll_option_view(request, ptrip_id):
    """Organizer adds an option. For DATE options: required start & end date, optional title, no other fields."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can manage options.")

    section = request.POST.get('section', '').strip().upper()
    if section not in SECTION_META:
        messages.error(request, "Invalid option section.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    target_poll = None
    poll_id = request.POST.get('poll_id', '').strip()
    if poll_id:
        target_poll = get_object_or_404(TripPoll, id=poll_id, potential_trip=ptrip)

    title = request.POST.get('title', '').strip()
    start_date = parse_date(request.POST.get('start_date', '').strip()) if request.POST.get('start_date') else None
    end_date = parse_date(request.POST.get('end_date', '').strip()) if request.POST.get('end_date') else None

    if section == 'DATE':
        if not start_date or not end_date:
            messages.error(request, "Both start date and end date are required for availability date options.")
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
        if end_date < start_date:
            messages.error(request, "End date cannot be before start date.")
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
        title = _format_date_range_label(start_date, end_date)
        PollOption.objects.create(
            potential_trip=ptrip,
            poll=target_poll,
            section='DATE',
            title=title[:150],
            start_date=start_date,
            end_date=end_date,
            added_by_user=current_user,
        )
        if target_poll and not target_poll.enable_dates:
            target_poll.enable_dates = True
            target_poll.save(update_fields=['enable_dates', 'updated_at'])
    else:
        if start_date and end_date and end_date < start_date:
            messages.error(request, "End date cannot be before start date.")
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
        if not title:
            messages.error(request, "Option title is required.")
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

        cost_per_night, err1 = _parse_decimal(request.POST.get('cost_per_night'))
        total_cost, err2 = _parse_decimal(request.POST.get('total_cost'))
        link, link_err = _parse_link(request.POST.get('link'))
        if err1 or err2 or link_err:
            messages.error(request, err1 or err2 or link_err)
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

        created_opt = PollOption.objects.create(
            potential_trip=ptrip,
            poll=target_poll if section == 'PLACE' else None,
            section=section,
            title=title[:150],
            subtitle=request.POST.get('subtitle', '').strip()[:150] or None,
            item_subtype=request.POST.get('item_subtype', '').strip()[:50] or None,
            start_date=start_date,
            end_date=end_date,
            location=request.POST.get('location', '').strip()[:255] or None,
            link=link,
            cost_per_night=cost_per_night,
            total_cost=total_cost,
            currency=request.POST.get('currency', ptrip.currency or 'USD').strip()[:3] or 'USD',
            additional_notes=request.POST.get('additional_notes', '').strip() or None,
            added_by_user=current_user,
        )
        if target_poll and section == 'PLACE' and not target_poll.enable_places:
            target_poll.enable_places = True
            target_poll.save(update_fields=['enable_places', 'updated_at'])
        elif target_poll and section in DIMENSION_ORDER:
            target_poll.selected_options.add(created_opt)

    # Auto-enable the section on ptrip for legacy compatibility
    if not target_poll:
        toggle_field = SECTION_META[section]['toggle_field']
        if not getattr(ptrip, toggle_field):
            setattr(ptrip, toggle_field, True)
            ptrip.save(update_fields=[toggle_field, 'updated_at'])

    messages.success(request, f"Added '{title}' to {SECTION_META[section]['label']}.")
    anchor = f"#poll-{target_poll.id}" if target_poll else f"#section-{SECTION_META[section]['slug']}"
    return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}{anchor}")


@require_POST
def edit_poll_option_view(request, ptrip_id, option_id):
    """Organizer edits an existing PollOption."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can edit options.")

    option = get_object_or_404(PollOption, id=option_id, potential_trip=ptrip)
    title = request.POST.get('title', '').strip()
    start_date = parse_date(request.POST.get('start_date', '').strip()) if request.POST.get('start_date') else None
    end_date = parse_date(request.POST.get('end_date', '').strip()) if request.POST.get('end_date') else None

    if option.section == 'DATE':
        if not start_date or not end_date:
            messages.error(request, "Both start date and end date are required for availability date options.")
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
        if end_date < start_date:
            messages.error(request, "End date cannot be before start date.")
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
        option.title = _format_date_range_label(start_date, end_date)[:150]
        option.start_date = start_date
        option.end_date = end_date
        option.subtitle = None
        option.location = None
        option.link = None
        option.cost_per_night = None
        option.total_cost = None
        option.additional_notes = None
        option.save()
    else:
        if not title:
            messages.error(request, "Option title cannot be empty.")
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)
        if start_date and end_date and end_date < start_date:
            messages.error(request, "End date cannot be before start date.")
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

        cost_per_night, err1 = _parse_decimal(request.POST.get('cost_per_night'))
        total_cost, err2 = _parse_decimal(request.POST.get('total_cost'))
        link, link_err = _parse_link(request.POST.get('link'))
        if err1 or err2 or link_err:
            messages.error(request, err1 or err2 or link_err)
            return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

        option.title = title[:150]
        option.subtitle = request.POST.get('subtitle', '').strip()[:150] or None
        option.item_subtype = request.POST.get('item_subtype', '').strip()[:50] or None
        option.start_date = start_date
        option.end_date = end_date
        option.location = request.POST.get('location', '').strip()[:255] or None
        option.link = link
        option.cost_per_night = cost_per_night
        option.total_cost = total_cost
        option.additional_notes = request.POST.get('additional_notes', '').strip() or None
        option.save()

    messages.success(request, f"Updated '{option.title}'.")
    return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}#section-{SECTION_META[option.section]['slug']}")


@require_POST
def delete_poll_option_view(request, ptrip_id, option_id):
    """Organizer deletes a PollOption."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can delete options.")

    option = get_object_or_404(PollOption, id=option_id, potential_trip=ptrip)
    title = option.title
    option.delete()
    messages.success(request, f"Removed option '{title}'.")
    return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)


@require_POST
def lock_potential_trip_selection_view(request, ptrip_id):
    """Locks or unlocks the winning DATE or PLACE option to transition into Stage 2 (Stay/lodging)."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can lock selections.")

    target = request.POST.get('target', '').strip().upper()  # DATE or PLACE
    option_id = request.POST.get('option_id', '').strip()
    action = request.POST.get('action', 'lock').strip().lower()

    if target == 'DATE':
        if action == 'unlock' or not option_id:
            ptrip.locked_date_option = None
            messages.info(request, "Date selection unlocked.")
        else:
            opt = get_object_or_404(PollOption, id=option_id, potential_trip=ptrip, section='DATE')
            ptrip.locked_date_option = opt
            messages.success(request, f"Locked dates: '{opt.title}'.")
    elif target == 'PLACE':
        if action == 'unlock' or not option_id:
            ptrip.locked_place_option = None
            messages.info(request, "Place selection unlocked.")
        else:
            opt = get_object_or_404(PollOption, id=option_id, potential_trip=ptrip, section='PLACE')
            ptrip.locked_place_option = opt
            messages.success(request, f"Locked location: '{opt.title}'.")
    else:
        messages.error(request, "Invalid lock target.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    if ptrip.status != 'CONVERTED':
        if ptrip.locked_date_option_id or ptrip.locked_place_option_id:
            ptrip.status = 'DATES_LOCKED'
        else:
            ptrip.status = 'POLLING'
    ptrip.save()

    return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)


@require_POST
def add_organizer_comment_view(request, ptrip_id):
    """Organizer posts a comment on an option or general poll thread from the workspace."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can comment here.")

    body = request.POST.get('body', '').strip()
    if not body:
        messages.error(request, "Comment cannot be empty.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    option = None
    option_id = request.POST.get('option_id', '').strip()
    if option_id:
        option = get_object_or_404(PollOption, id=option_id, potential_trip=ptrip)

    participant = _get_or_create_organizer_participant(ptrip, current_user)
    PollComment.objects.create(
        potential_trip=ptrip,
        option=option,
        participant=participant,
        author_user=current_user,
        author_name=current_user.full_name or f"@{current_user.handle}",
        body=body,
    )
    messages.success(request, "Comment posted.")
    anchor = f"#option-{option.id}" if option else "#general-discussion"
    return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}{anchor}")


@require_POST
def convert_potential_trip_view(request, ptrip_id):
    """
    Converts a PotentialTrip into a real TripSpace (Trip) with winning dates, location,
    selected dimension items (Stay, Move, Taste, Play), and participating Sonderring users.
    """
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(
        PotentialTrip.objects.select_related('locked_date_option', 'locked_place_option', 'converted_trip'),
        id=ptrip_id
    )
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can convert this Potential Trip.")

    if ptrip.converted_trip:
        messages.info(request, "This Potential Trip has already been converted to a TripSpace.")
        return redirect('core:trip_workspace', trip_id=ptrip.converted_trip.id)

    title = request.POST.get('title', '').strip() or ptrip.title
    location = request.POST.get('location', '').strip()
    if not location:
        location = (
            ptrip.locked_place_option.title if ptrip.locked_place_option
            else (ptrip.location or "Location TBD")
        )

    desc_parts = []
    submitted_desc = request.POST.get('description', '').strip()
    if submitted_desc:
        desc_parts.append(submitted_desc)
    elif ptrip.description:
        desc_parts.append(ptrip.description)
    if ptrip.additional_notes and ptrip.additional_notes not in '\n'.join(desc_parts):
        desc_parts.append(f"Notes: {ptrip.additional_notes}")
    description = '\n\n'.join(desc_parts) or None

    # Resolve time granularity & dates safely against Trip check constraints
    granularity = request.POST.get('time_granularity', '').strip() or 'YEAR'
    start_date = parse_date(request.POST.get('start_date', '').strip()) if request.POST.get('start_date') else None
    end_date = parse_date(request.POST.get('end_date', '').strip()) if request.POST.get('end_date') else None

    if not start_date and ptrip.locked_date_option and ptrip.locked_date_option.start_date:
        start_date = ptrip.locked_date_option.start_date
        end_date = ptrip.locked_date_option.end_date or start_date
    elif not start_date and ptrip.start_date:
        start_date = ptrip.start_date
        end_date = ptrip.end_date or start_date

    raw_year = request.POST.get('year', '').strip()
    try:
        year_val = int(raw_year) if raw_year else (start_date.year if start_date else timezone.now().year)
    except ValueError:
        year_val = timezone.now().year

    season = request.POST.get('season', '').strip() or None
    raw_start_month = request.POST.get('start_month', '').strip()
    raw_end_month = request.POST.get('end_month', '').strip()
    start_month = int(raw_start_month) if raw_start_month.isdigit() and 1 <= int(raw_start_month) <= 12 else None
    end_month = int(raw_end_month) if raw_end_month.isdigit() and 1 <= int(raw_end_month) <= 12 else None

    if start_date and end_date and end_date >= start_date:
        if granularity not in ('EXACT_RANGE', 'SEASON_YEAR', 'MONTH', 'YEAR'):
            granularity = 'EXACT_RANGE'
        elif granularity == 'EXACT_RANGE':
            year_val = start_date.year
    elif granularity == 'EXACT_RANGE':
        # Cannot store EXACT_RANGE without both start and end dates
        granularity = 'YEAR'

    if granularity == 'SEASON_YEAR' and season not in ('SPRING', 'SUMMER', 'FALL', 'WINTER'):
        granularity = 'YEAR'
        season = None
    if granularity == 'MONTH':
        if not start_month:
            granularity = 'YEAR'
        elif end_month and end_month < start_month:
            end_month = start_month

    def _to_aware_dt(d):
        if not d:
            return None
        dt = datetime.datetime.combine(d, datetime.time(0, 0))
        if settings.USE_TZ:
            dt = timezone.make_aware(dt)
        return dt

    trip_start_dt = _to_aware_dt(start_date)
    trip_end_dt = _to_aware_dt(end_date)

    stay_valid_types = {c[0] for c in Stay.PLACE_TYPE_CHOICES}
    move_valid_modes = {c[0] for c in Move.MODE_CHOICES}
    taste_valid_types = {c[0] for c in Taste.TASTE_TYPE_CHOICES}
    play_valid_types = {c[0] for c in Play.PLAY_TYPE_CHOICES}

    imported_count = 0

    with transaction.atomic():
        trip = Trip.objects.create(
            title=title[:150],
            location=location[:255],
            description=description,
            status='UPCOMING',
            time_granularity=granularity,
            season=season if granularity == 'SEASON_YEAR' else None,
            year=year_val,
            start_date=start_date if granularity == 'EXACT_RANGE' else None,
            end_date=end_date if granularity == 'EXACT_RANGE' else None,
            start_month=start_month if granularity == 'MONTH' else None,
            end_month=end_month if granularity == 'MONTH' else None,
            created_by=current_user,
            updated_by=current_user,
        )

        TripMember.objects.get_or_create(
            trip=trip,
            user=current_user,
            defaults={'role': 'OWNER'}
        )

        # Optionally invite registered poll participants as EDITOR trippers
        selected_member_ids = set(request.POST.getlist('invite_participant_ids'))
        if selected_member_ids:
            reg_parts = ptrip.participants.filter(
                id__in=selected_member_ids,
                user__isnull=False
            ).select_related('user')
            for part in reg_parts:
                if part.user_id != current_user.id:
                    TripMember.objects.get_or_create(
                        trip=trip,
                        user=part.user,
                        defaults={'role': 'EDITOR'}
                    )

        # Carry over selected dimension options into Stay / Move / Taste / Play items
        dim_options = ptrip.options.filter(section__in=DIMENSION_ORDER).order_by('created_at')
        for opt in dim_options:
            action = request.POST.get(f"option_import_{opt.id}", 'SKIP').strip().upper()
            if action not in ('IDEA', 'CONFIRMED'):
                continue

            item_desc_lines = []
            if opt.subtitle:
                item_desc_lines.append(opt.subtitle)
            if opt.cost_per_night is not None:
                item_desc_lines.append(f"Cost per night: {_format_currency(opt.cost_per_night, opt.currency)}")
            if opt.additional_notes:
                item_desc_lines.append(opt.additional_notes)
            item_desc = '\n'.join(item_desc_lines) or None

            if opt.section == 'STAY':
                stay_status = action
                ci = trip_start_dt
                co = trip_end_dt
                if stay_status == 'CONFIRMED' and not (ci and co):
                    stay_status = 'IDEA'
                place_type = opt.item_subtype if opt.item_subtype in stay_valid_types else 'Home'
                Stay.objects.create(
                    trip=trip,
                    title=opt.title[:150],
                    status=stay_status,
                    place_type=place_type,
                    address=opt.location or location,
                    check_in=ci,
                    check_out=co,
                    total_price=opt.total_cost,
                    currency=opt.currency or 'USD',
                    booking_link=opt.link,
                    description=item_desc,
                    created_by=current_user,
                    updated_by=current_user,
                )
                imported_count += 1

            elif opt.section == 'MOVE':
                move_status = action
                dep = trip_start_dt
                if move_status == 'CONFIRMED' and not dep:
                    move_status = 'IDEA'
                mode = opt.item_subtype if opt.item_subtype in move_valid_modes else 'Car'
                Move.objects.create(
                    trip=trip,
                    title=opt.title[:150],
                    mode=mode,
                    status=move_status,
                    destination_address=opt.location or location,
                    departure_time=dep,
                    price=opt.total_cost,
                    currency=opt.currency or 'USD',
                    booking_link=opt.link,
                    description=item_desc,
                    created_by=current_user,
                    updated_by=current_user,
                )
                imported_count += 1

            elif opt.section == 'TASTE':
                taste_status = action
                st = trip_start_dt
                if taste_status == 'CONFIRMED' and not st:
                    taste_status = 'IDEA'
                taste_type = opt.item_subtype if opt.item_subtype in taste_valid_types else 'Food'
                Taste.objects.create(
                    trip=trip,
                    title=opt.title[:150],
                    taste_type=taste_type,
                    status=taste_status,
                    address=opt.location,
                    start_time=st,
                    price=opt.total_cost,
                    currency=opt.currency or 'USD',
                    link=opt.link,
                    description=item_desc,
                    created_by=current_user,
                    updated_by=current_user,
                )
                imported_count += 1

            elif opt.section == 'PLAY':
                play_status = action
                st = trip_start_dt
                if play_status == 'CONFIRMED' and not st:
                    play_status = 'IDEA'
                play_type = opt.item_subtype if opt.item_subtype in play_valid_types else 'Outdoors'
                Play.objects.create(
                    trip=trip,
                    title=opt.title[:150],
                    play_type=play_type,
                    status=play_status,
                    address=opt.location,
                    start_time=st,
                    price=opt.total_cost,
                    currency=opt.currency or 'USD',
                    link=opt.link,
                    description=item_desc,
                    created_by=current_user,
                    updated_by=current_user,
                )
                imported_count += 1

        ptrip.status = 'CONVERTED'
        ptrip.converted_trip = trip
        ptrip.save(update_fields=['status', 'converted_trip', 'updated_at'])

    messages.success(
        request,
        f"Converted '{ptrip.title}' into TripSpace '{trip.title}' with {imported_count} carried-over item(s)!"
    )
    return redirect('core:trip_workspace', trip_id=trip.id)


@require_POST
def delete_potential_trip_view(request, ptrip_id):
    """Deletes a PotentialTrip poll (never deletes a converted TripSpace)."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can delete this Potential Trip.")

    title = ptrip.title
    ptrip.delete()
    messages.success(request, f"Potential Trip '{title}' deleted.")
    return redirect('core:potential_trips_list')


# ==========================================
# Public Non-User Poll Views (/plan/<token>/)
# ==========================================

def public_poll_view(request, share_token):
    """
    Zero-signup public voting & commenting page for non-users (and signed-in friends).
    Supports both specific TripPoll tokens and legacy PotentialTrip tokens.
    Never exposes private TripSpace data even after conversion.
    """
    ptrip, poll = _resolve_public_poll(share_token)
    poll_obj = poll if poll is not None else ptrip

    current_user = get_current_user(request)
    participant = _get_guest_participant(request, ptrip, current_user=current_user, poll=poll)

    ctx = _build_poll_context(ptrip, active_participant=participant, poll=poll)

    # Check if logged-in viewer is a member of the converted TripSpace (safe link display only)
    can_view_converted_trip = False
    if ptrip.converted_trip and current_user:
        is_member = (
            ptrip.converted_trip.created_by_id == current_user.id or
            TripMember.objects.filter(trip=ptrip.converted_trip, user=current_user).exists()
        )
        can_view_converted_trip = is_member

    edit_link = None
    if participant:
        edit_link = request.build_absolute_uri(
            f"{reverse('core:public_poll', args=[poll_obj.share_token])}?edit={participant.edit_token}"
        )

    ctx.update({
        'current_user': current_user,
        'participant': participant,
        'edit_link': edit_link,
        'saved': request.GET.get('saved') == '1',
        'can_view_converted_trip': can_view_converted_trip,
    })

    response = render(request, 'public_potential_trip.html', ctx)
    if participant and request.GET.get('edit'):
        _attach_participant_cookie(response, ptrip, participant, poll=poll)
    return response


@require_POST
def public_poll_submit_view(request, share_token):
    """
    Submits or updates votes (and optional flexibility/transport time) from a non-user or logged-in user.
    Supports both specific TripPoll tokens and legacy PotentialTrip tokens.
    """
    ptrip, poll = _resolve_public_poll(share_token)
    poll_obj = poll if poll is not None else ptrip
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    if not poll_obj.is_open:
        if is_ajax:
            return JsonResponse({'error': 'This poll is closed.'}, status=400)
        messages.error(request, "This poll is no longer accepting responses.")
        return redirect('core:public_poll', share_token=share_token)

    # Honeypot anti-spam trap
    if request.POST.get('website_url'):
        if is_ajax:
            return JsonResponse({'status': 'ok'})
        return redirect(f"{reverse('core:public_poll', args=[share_token])}?saved=1")

    # Basic IP rate limit for public abuse protection
    rate_key = f"poll_vote_rl:{poll_obj.id}:{get_client_ip(request)}"
    if is_rate_limited(rate_key, max_attempts=120):
        if is_ajax:
            return JsonResponse({'error': 'Too many requests. Please slow down.'}, status=429)
        messages.error(request, "Too many requests. Please wait a moment and try again.")
        return redirect('core:public_poll', share_token=share_token)
    increment_rate_limit(rate_key, window_seconds=300)

    current_user = get_current_user(request)
    participant = _get_guest_participant(request, ptrip, current_user=current_user, poll=poll)

    display_name = request.POST.get('display_name', '').strip()

    single_option_id = request.POST.get('option_id', '').strip()
    single_value = request.POST.get('vote_value', '').strip().upper()

    if poll is not None:
        seen_ids = set()
        all_options = []
        for o in list(poll.poll_options.all()) + list(poll.selected_options.all()):
            if o.id not in seen_ids:
                seen_ids.add(o.id)
                all_options.append(o)
    else:
        all_options = list(ptrip.options.filter(poll__isnull=True))

    if not single_option_id and poll_obj.enable_dates:
        date_opts = [o for o in all_options if o.section == 'DATE']
        if date_opts:
            existing_date_votes = set()
            if participant:
                existing_date_votes = set(
                    PollVote.objects.filter(
                        participant=participant,
                        option__in=date_opts
                    ).values_list('option_id', flat=True)
                )
            missing_dates = []
            for d_opt in date_opts:
                submitted = request.POST.get(f'vote_{d_opt.id}', '').strip().upper()
                if submitted not in PollVote.VALID_BY_SECTION['DATE'] and d_opt.id not in existing_date_votes:
                    missing_dates.append(d_opt.title)
            if missing_dates:
                err_msg = "Please select your availability for every date row."
                if is_ajax:
                    return JsonResponse({'error': err_msg}, status=400)
                messages.error(request, err_msg)
                return redirect('core:public_poll', share_token=share_token)

    if participant is None:
        if not display_name and current_user:
            display_name = current_user.full_name or current_user.handle
        if not display_name:
            display_name = _next_anonymous_name(ptrip, poll=poll)

        participant = PollParticipant.objects.create(
            potential_trip=ptrip,
            poll=poll,
            user=current_user if current_user else None,
            display_name=display_name[:100],
            email=(current_user.email if current_user else None),
        )
    else:
        if display_name and display_name != participant.display_name:
            participant.display_name = display_name[:100]
            participant.save(update_fields=['display_name', 'updated_at'])

    if single_option_id:
        option = get_object_or_404(PollOption, id=single_option_id, potential_trip=ptrip)
        valid_values = PollVote.VALID_BY_SECTION.get(option.section, set())
        if single_value == 'CLEAR' or not single_value:
            PollVote.objects.filter(option=option, participant=participant).delete()
            new_value = ''
        elif single_value in valid_values:
            if option.section == 'PLACE':
                existing = PollVote.objects.filter(option=option, participant=participant, value=single_value).first()
                if existing and request.POST.get('toggle') == '1':
                    existing.delete()
                    new_value = ''
                else:
                    PollVote.objects.get_or_create(option=option, participant=participant, value=single_value)
                    new_value = single_value
            else:
                existing = PollVote.objects.filter(option=option, participant=participant).first()
                if existing and existing.value == single_value and request.POST.get('toggle') == '1':
                    existing.delete()
                    new_value = ''
                else:
                    PollVote.objects.filter(option=option, participant=participant).exclude(value=single_value).delete()
                    PollVote.objects.get_or_create(option=option, participant=participant, value=single_value)
                    new_value = single_value
        else:
            if is_ajax:
                return JsonResponse({'error': 'Invalid vote value.'}, status=400)
            messages.error(request, "Invalid vote value.")
            return redirect('core:public_poll', share_token=share_token)

        if is_ajax:
            votes_qs = option.votes.select_related('participant').all()
            counts = Counter(v.value for v in votes_qs)
            resp = JsonResponse({
                'status': 'ok',
                'option_id': str(option.id),
                'my_vote': new_value,
                'counts': dict(counts),
                'net_score': counts.get('UP', 0) - counts.get('DOWN', 0),
                'participant_name': participant.display_name,
            })
            return _attach_participant_cookie(resp, ptrip, participant, poll=poll)

        resp = redirect(f"{reverse('core:public_poll', args=[share_token])}?saved=1")
        return _attach_participant_cookie(resp, ptrip, participant, poll=poll)

    # Full-form submission
    places_grid_present = request.POST.get('places_grid_present') == '1'

    with transaction.atomic():
        for opt in all_options:
            key = f'vote_{opt.id}'
            valid_values = PollVote.VALID_BY_SECTION.get(opt.section, set())

            if opt.section == 'PLACE':
                if key in request.POST or places_grid_present:
                    submitted_vals = {
                        v.strip().upper()
                        for v in request.POST.getlist(key)
                        if v.strip().upper() in valid_values
                    }
                    PollVote.objects.filter(option=opt, participant=participant).exclude(value__in=submitted_vals).delete()
                    for val in submitted_vals:
                        PollVote.objects.get_or_create(option=opt, participant=participant, value=val)
            else:
                if key in request.POST:
                    cleaned_val = request.POST.get(key, '').strip().upper()
                    if cleaned_val in valid_values:
                        PollVote.objects.filter(option=opt, participant=participant).exclude(value=cleaned_val).delete()
                        PollVote.objects.get_or_create(option=opt, participant=participant, value=cleaned_val)

        # Flexibility (dropdown checkbox) & Max Transport Time (dropdown) + legacy constraints
        update_fields = []
        legacy_constraints = (poll is None and ptrip.enable_constraints)
        if poll_obj.enable_flexibility:
            allowed_flex = {
                (item.get('label') if isinstance(item, dict) else str(item))
                for item in (poll_obj.flexibility_options or [])
            }
            raw_flex = [v.strip()[:100] for v in request.POST.getlist('flexibility_choices') if v.strip()]
            selected_flex = [v for v in raw_flex if v in allowed_flex] if allowed_flex else raw_flex
            participant.flexibility_selections = selected_flex
            participant.preferred_length = ', '.join(selected_flex)[:100] if selected_flex else None
            update_fields.extend(['flexibility_selections', 'preferred_length'])
        elif legacy_constraints and 'preferred_length' in request.POST:
            pref_len = request.POST.get('preferred_length', '').strip()[:100]
            participant.preferred_length = pref_len or None
            update_fields.append('preferred_length')

        if (poll_obj.enable_transport_time or legacy_constraints) and 'travel_time_tolerance' in request.POST:
            travel_tol = request.POST.get('travel_time_tolerance', '').strip()[:100]
            participant.travel_time_tolerance = travel_tol or None
            update_fields.append('travel_time_tolerance')

        if legacy_constraints and 'constraint_notes' in request.POST:
            c_notes = request.POST.get('constraint_notes', '').strip()
            participant.constraint_notes = c_notes or None
            update_fields.append('constraint_notes')

        if update_fields:
            update_fields.append('updated_at')
            participant.save(update_fields=list(dict.fromkeys(update_fields)))

    messages.success(request, "Your poll responses have been saved!")
    resp = redirect(f"{reverse('core:public_poll', args=[share_token])}?saved=1")
    return _attach_participant_cookie(resp, ptrip, participant, poll=poll)


@require_POST
def public_poll_comment_view(request, share_token):
    """Non-user or logged-in user posts a comment on an option or general poll thread."""
    ptrip, poll = _resolve_public_poll(share_token)
    poll_obj = poll if poll is not None else ptrip
    if not poll_obj.is_open:
        messages.error(request, "This poll is closed for new comments.")
        return redirect('core:public_poll', share_token=share_token)

    if request.POST.get('website_url'):
        return redirect('core:public_poll', share_token=share_token)

    body = request.POST.get('body', '').strip()
    if not body:
        messages.error(request, "Please write a comment before posting.")
        return redirect('core:public_poll', share_token=share_token)

    current_user = get_current_user(request)
    participant = _get_guest_participant(request, ptrip, current_user=current_user, poll=poll)
    display_name = request.POST.get('display_name', '').strip()

    if participant is None:
        if not display_name and current_user:
            display_name = current_user.full_name or current_user.handle
        if not display_name:
            display_name = _next_anonymous_name(ptrip, poll=poll)
        participant = PollParticipant.objects.create(
            potential_trip=ptrip,
            poll=poll,
            user=current_user if current_user else None,
            display_name=display_name[:100],
            email=current_user.email if current_user else None,
        )

    option = None
    option_id = request.POST.get('option_id', '').strip()
    if option_id:
        option = get_object_or_404(PollOption, id=option_id, potential_trip=ptrip)

    PollComment.objects.create(
        potential_trip=ptrip,
        poll=poll,
        option=option,
        participant=participant,
        author_user=current_user if current_user else None,
        author_name=participant.display_name,
        body=body,
    )

    messages.success(request, "Comment added!")
    anchor = f"#option-{option.id}" if option else "#general-discussion"
    resp = redirect(f"{reverse('core:public_poll', args=[share_token])}{anchor}")
    return _attach_participant_cookie(resp, ptrip, participant, poll=poll)


@require_POST
def public_poll_suggest_option_view(request, share_token):
    """Allows non-users to suggest an option when enabled."""
    ptrip, poll = _resolve_public_poll(share_token)
    poll_obj = poll if poll is not None else ptrip
    if not poll_obj.is_open or not poll_obj.allow_guest_options:
        messages.error(request, "Guest suggestions are not enabled on this poll.")
        return redirect('core:public_poll', share_token=share_token)

    if request.POST.get('website_url'):
        return redirect('core:public_poll', share_token=share_token)

    section = request.POST.get('section', '').strip().upper()
    if section not in SECTION_META or not poll_obj.is_section_enabled(section):
        messages.error(request, "That section is not open for suggestions.")
        return redirect('core:public_poll', share_token=share_token)

    current_user = get_current_user(request)
    participant = _get_guest_participant(request, ptrip, current_user=current_user, poll=poll)
    display_name = request.POST.get('display_name', '').strip()

    if participant is None:
        if not display_name and current_user:
            display_name = current_user.full_name or current_user.handle
        if not display_name:
            display_name = _next_anonymous_name(ptrip, poll=poll)
        participant = PollParticipant.objects.create(
            potential_trip=ptrip,
            poll=poll,
            user=current_user if current_user else None,
            display_name=display_name[:100],
            email=current_user.email if current_user else None,
        )

    title = request.POST.get('title', '').strip()
    start_date = parse_date(request.POST.get('start_date', '').strip()) if request.POST.get('start_date') else None
    end_date = parse_date(request.POST.get('end_date', '').strip()) if request.POST.get('end_date') else None

    if section == 'DATE':
        if not start_date or not end_date:
            messages.error(request, "Both start date and end date are required for a date suggestion.")
            return redirect('core:public_poll', share_token=share_token)
        if end_date < start_date:
            messages.error(request, "End date cannot be before start date.")
            return redirect('core:public_poll', share_token=share_token)
        title = _format_date_range_label(start_date, end_date)
        opt = PollOption.objects.create(
            potential_trip=ptrip,
            poll=poll,
            section='DATE',
            title=title[:150],
            start_date=start_date,
            end_date=end_date,
            added_by_user=current_user if current_user else None,
            added_by_participant=participant,
        )
    else:
        if start_date and end_date and end_date < start_date:
            messages.error(request, "End date cannot be before start date.")
            return redirect('core:public_poll', share_token=share_token)
        if not title:
            messages.error(request, "Please provide a name for your suggestion.")
            return redirect('core:public_poll', share_token=share_token)

        cost_per_night, err1 = _parse_decimal(request.POST.get('cost_per_night'))
        total_cost, err2 = _parse_decimal(request.POST.get('total_cost'))
        link, link_err = _parse_link(request.POST.get('link'))
        if err1 or err2 or link_err:
            messages.error(request, err1 or err2 or link_err)
            return redirect('core:public_poll', share_token=share_token)

        opt = PollOption.objects.create(
            potential_trip=ptrip,
            poll=poll if section == 'PLACE' else None,
            section=section,
            title=title[:150],
            subtitle=request.POST.get('subtitle', '').strip()[:150] or None,
            item_subtype=request.POST.get('item_subtype', '').strip()[:50] or None,
            start_date=start_date,
            end_date=end_date,
            location=request.POST.get('location', '').strip()[:255] or None,
            link=link,
            cost_per_night=cost_per_night,
            total_cost=total_cost,
            currency=ptrip.currency or 'USD',
            additional_notes=request.POST.get('additional_notes', '').strip() or None,
            added_by_user=current_user if current_user else None,
            added_by_participant=participant,
        )
        if poll is not None and section in DIMENSION_ORDER:
            poll.selected_options.add(opt)

    default_vote = {'DATE': 'WORKS', 'PLACE': 'LOVE'}.get(section, 'UP')
    PollVote.objects.get_or_create(
        option=opt,
        participant=participant,
        value=default_vote,
    )

    messages.success(request, f"Added your suggestion '{opt.title}'!")
    resp = redirect(f"{reverse('core:public_poll', args=[share_token])}#option-{opt.id}")
    return _attach_participant_cookie(resp, ptrip, participant, poll=poll)


@require_POST
def public_poll_switch_guest_view(request, share_token):
    """Clears the signed guest cookie so another person on the same device can vote."""
    ptrip, poll = _resolve_public_poll(share_token)
    cookie_target_id = poll.id if poll is not None else ptrip.id
    resp = redirect('core:public_poll', share_token=share_token)
    resp.delete_cookie(_poll_cookie_name(cookie_target_id))
    messages.info(request, "Switched to a new guest ballot.")
    return resp
