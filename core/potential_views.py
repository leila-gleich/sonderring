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
from decimal import Decimal, InvalidOperation
from collections import Counter

from django.conf import settings
from django.contrib import messages
from django.core.signing import BadSignature
from django.db import transaction
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from .models import (
    Trip, TripMember, Stay, Move, Taste, Play,
    PotentialTrip, PollParticipant, PollOption, PollVote, PollComment,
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

LENGTH_CHOICES = ['Fri – Sun', 'Thurs – Mon', 'Long Weekend (3–4 nights)', 'Full Week (5+ nights)', 'Flexible / Depends']
TRAVEL_TIME_CHOICES = ['1–2 hrs', '2–3 hrs', '3–4 hrs', '4+ hrs', 'Open to flying']

TOGGLE_SLUG_TO_FIELD = {
    'dates': 'enable_dates',
    'places': 'enable_places',
    'constraints': 'enable_constraints',
    'stay': 'enable_stay',
    'move': 'enable_move',
    'taste': 'enable_taste',
    'play': 'enable_play',
}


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


def _poll_cookie_name(ptrip_id) -> str:
    return f"sonderring_poll_{str(ptrip_id).replace('-', '')}"


def _poll_cookie_salt(ptrip_id) -> str:
    return f"sonderring.poll.participant.{ptrip_id}"


def _get_guest_participant(request, ptrip: PotentialTrip, current_user=None):
    """
    Resolves the active PollParticipant for a visitor:
    1. Logged-in Sonderring UserProfile (if they already participated on this poll)
    2. Explicit ?edit=<edit_token> query parameter
    3. Signed HttpOnly cookie for this poll
    """
    if current_user:
        existing = PollParticipant.objects.filter(potential_trip=ptrip, user=current_user).first()
        if existing:
            return existing

    edit_param = request.GET.get('edit', '').strip()
    if edit_param:
        part = PollParticipant.objects.filter(potential_trip=ptrip, edit_token=edit_param).first()
        if part:
            return part

    cookie_name = _poll_cookie_name(ptrip.id)
    if cookie_name in request.COOKIES:
        try:
            token = request.get_signed_cookie(cookie_name, salt=_poll_cookie_salt(ptrip.id))
            part = PollParticipant.objects.filter(potential_trip=ptrip, edit_token=token).first()
            if part:
                return part
        except (BadSignature, KeyError):
            pass

    return None


def _attach_participant_cookie(response, ptrip: PotentialTrip, participant: PollParticipant):
    response.set_signed_cookie(
        _poll_cookie_name(ptrip.id),
        participant.edit_token,
        salt=_poll_cookie_salt(ptrip.id),
        max_age=60 * 60 * 24 * 60,  # 60 days
        httponly=True,
        samesite='Lax',
        secure=not settings.DEBUG,
    )
    return response


def _get_or_create_organizer_participant(ptrip: PotentialTrip, user):
    participant, _ = PollParticipant.objects.get_or_create(
        potential_trip=ptrip,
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
    my_vote = participant_vote_map.get(option.id)

    info = {
        'obj': option,
        'id': option.id,
        'section': option.section,
        'title': option.title,
        'subtitle': option.subtitle,
        'item_subtype': option.item_subtype,
        'start_date': option.start_date,
        'end_date': option.end_date,
        'formatted_dates': option.formatted_dates,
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
        positive = love + interested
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


def _build_poll_context(ptrip: PotentialTrip, active_participant=None):
    participants = list(ptrip.participants.select_related('user').all())
    options = list(
        ptrip.options
        .select_related('added_by_user', 'added_by_participant')
        .prefetch_related('votes__participant', 'comments')
        .all()
    )
    general_comments = list(
        ptrip.comments.filter(option__isnull=True).select_related('participant', 'author_user')
    )

    participant_vote_map = {}
    if active_participant:
        for opt in options:
            for v in opt.votes.all():
                if v.participant_id == active_participant.id:
                    participant_vote_map[opt.id] = v.value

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

    # Build who-voted-what matrix rows for Dates & Places
    vote_lookup = {}
    for opt in options:
        for v in opt.votes.all():
            vote_lookup[(v.participant_id, opt.id)] = v.value

    date_matrix_rows = []
    for p in participants:
        date_matrix_rows.append({
            'participant': p,
            'cells': [vote_lookup.get((p.id, o['id']), '') for o in grouped['DATE']],
        })

    place_matrix_rows = []
    for p in participants:
        place_matrix_rows.append({
            'participant': p,
            'cells': [vote_lookup.get((p.id, o['id']), '') for o in grouped['PLACE']],
        })

    # Constraint tallies
    length_counts = Counter(p.preferred_length for p in participants if p.preferred_length)
    travel_counts = Counter(p.travel_time_tolerance for p in participants if p.travel_time_tolerance)

    dimension_sections = []
    for dim_key in DIMENSION_ORDER:
        meta = SECTION_META[dim_key]
        dimension_sections.append({
            **meta,
            'enabled': ptrip.is_section_enabled(dim_key),
            'options': sorted(
                grouped[dim_key],
                key=lambda x: (-x['score'], -x['positive_count'], x['obj'].created_at)
            ),
        })

    # Suggest default title/location/dates for TripSpace Conversion modal
    best_date = next((o for o in grouped['DATE'] if o['is_locked']), None) or next((o for o in grouped['DATE'] if o['is_best_fit']), None) or (grouped['DATE'][0] if grouped['DATE'] else None)
    best_place = next((o for o in grouped['PLACE'] if o['is_locked']), None) or next((o for o in grouped['PLACE'] if o['is_best_fit']), None) or (grouped['PLACE'][0] if grouped['PLACE'] else None)

    convertible_options = []
    for dim_key in DIMENSION_ORDER:
        for opt_info in sorted(grouped[dim_key], key=lambda x: (-x['score'], -x['positive_count'])):
            convertible_options.append({
                **opt_info,
                'section_meta': SECTION_META[dim_key],
            })

    registered_participants = [p for p in participants if p.user_id and p.user_id != ptrip.created_by_id]

    return {
        'ptrip': ptrip,
        'participants': participants,
        'participant_count': total_participants,
        'date_options': grouped['DATE'],
        'place_options': grouped['PLACE'],
        'dimension_sections': dimension_sections,
        'enabled_dimension_sections': [d for d in dimension_sections if d['enabled']],
        'general_comments': general_comments,
        'date_matrix_rows': date_matrix_rows,
        'place_matrix_rows': place_matrix_rows,
        'length_summary': length_counts.most_common(),
        'travel_summary': travel_counts.most_common(),
        'length_choices': LENGTH_CHOICES,
        'travel_time_choices': TRAVEL_TIME_CHOICES,
        'section_meta': SECTION_META,
        'cost_per_night_fmt': _format_currency(ptrip.cost_per_night, ptrip.currency),
        'total_cost_fmt': _format_currency(ptrip.total_cost, ptrip.currency),
        'best_date': best_date,
        'best_place': best_place,
        'convertible_options': convertible_options,
        'registered_participants': registered_participants,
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
        .prefetch_related('participants', 'options')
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
    """Creates a new PotentialTrip poll with optional initial dates, places, costs, and notes."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    title = request.POST.get('title', '').strip()
    if not title:
        messages.error(request, "Please give your Potential Trip a title.")
        return redirect('core:potential_trips_list')

    cost_per_night, err1 = _parse_decimal(request.POST.get('cost_per_night'))
    total_cost, err2 = _parse_decimal(request.POST.get('total_cost'))
    if err1 or err2:
        messages.error(request, err1 or err2)
        return redirect('core:potential_trips_list')

    ptrip = PotentialTrip.objects.create(
        title=title,
        description=request.POST.get('description', '').strip() or None,
        cost_per_night=cost_per_night,
        total_cost=total_cost,
        currency=request.POST.get('currency', 'USD').strip()[:3] or 'USD',
        additional_notes=request.POST.get('additional_notes', '').strip() or None,
        created_by=current_user,
        enable_dates=('enable_dates' in request.POST),
        enable_places=('enable_places' in request.POST),
        enable_constraints=('enable_constraints' in request.POST),
        enable_stay=('enable_stay' in request.POST),
        enable_move=('enable_move' in request.POST),
        enable_taste=('enable_taste' in request.POST),
        enable_play=('enable_play' in request.POST),
        allow_guest_options=('allow_guest_options' in request.POST),
        show_voter_names=('show_voter_names' in request.POST),
    )

    # Seed any quick-add initial dates (one per line)
    raw_dates = request.POST.get('initial_dates', '')
    for line in raw_dates.splitlines():
        label = line.strip()
        if label:
            PollOption.objects.create(
                potential_trip=ptrip,
                section='DATE',
                title=label[:150],
                added_by_user=current_user,
            )

    # Seed any quick-add initial places (one per line)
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

    messages.success(request, f"Potential Trip '{ptrip.title}' created! Share the poll link with your group.")
    return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)


def potential_trip_workspace_view(request, ptrip_id):
    """Organizer workspace for configuring options, toggling dimensions, reviewing consensus, and converting."""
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

    organizer_participant = PollParticipant.objects.filter(potential_trip=ptrip, user=current_user).first()
    ctx = _build_poll_context(ptrip, active_participant=organizer_participant)
    public_poll_url = request.build_absolute_uri(reverse('core:public_poll', args=[ptrip.share_token]))

    ctx.update({
        'current_user': current_user,
        'all_users': get_demo_users(),
        'public_poll_url': public_poll_url,
        'organizer_participant': organizer_participant,
    })
    return render(request, 'potential_trip_workspace.html', ctx)


@require_POST
def edit_potential_trip_view(request, ptrip_id):
    """Updates PotentialTrip metadata, cost per night, total cost, additional notes, and settings."""
    current_user = get_current_user(request)
    if not current_user:
        return redirect('core:login')

    ptrip = get_object_or_404(PotentialTrip, id=ptrip_id)
    if ptrip.created_by_id != current_user.id:
        return HttpResponseForbidden("Only the organizer can edit this Potential Trip.")

    title = request.POST.get('title', '').strip()
    if not title:
        messages.error(request, "Title is required.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    cost_per_night, err1 = _parse_decimal(request.POST.get('cost_per_night'))
    total_cost, err2 = _parse_decimal(request.POST.get('total_cost'))
    if err1 or err2:
        messages.error(request, err1 or err2)
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    ptrip.title = title
    ptrip.description = request.POST.get('description', '').strip() or None
    ptrip.cost_per_night = cost_per_night
    ptrip.total_cost = total_cost
    ptrip.currency = request.POST.get('currency', ptrip.currency or 'USD').strip()[:3] or 'USD'
    ptrip.additional_notes = request.POST.get('additional_notes', '').strip() or None
    ptrip.allow_guest_options = ('allow_guest_options' in request.POST)
    ptrip.show_voter_names = ('show_voter_names' in request.POST)

    new_status = request.POST.get('status', '').strip()
    if ptrip.status != 'CONVERTED' and new_status in ('POLLING', 'DATES_LOCKED', 'ARCHIVED'):
        ptrip.status = new_status

    ptrip.save()
    messages.success(request, "Potential Trip settings updated.")
    return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)


@require_POST
def toggle_potential_trip_section_view(request, ptrip_id):
    """Enables or disables a poll section (dates, places, constraints, stay, move, taste, play)."""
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

    setattr(ptrip, field_name, new_val)
    ptrip.save(update_fields=[field_name, 'updated_at'])

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'section': slug, 'enabled': new_val})

    label = slug.capitalize()
    messages.success(request, f"{label} section {'enabled' if new_val else 'hidden'} on this poll.")
    return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)


@require_POST
def add_poll_option_view(request, ptrip_id):
    """Organizer adds an option (date, place, or dimension option with cost_per_night, total_cost, additional_notes)."""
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

    title = request.POST.get('title', '').strip()
    start_date = parse_date(request.POST.get('start_date', '').strip()) if request.POST.get('start_date') else None
    end_date = parse_date(request.POST.get('end_date', '').strip()) if request.POST.get('end_date') else None

    if start_date and end_date and end_date < start_date:
        messages.error(request, "End date cannot be before start date.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    # Auto-build title for DATE options if start/end dates provided without custom title
    if not title and section == 'DATE' and start_date:
        if end_date:
            title = f"{start_date.strftime('%b %d')} – {end_date.strftime('%b %d, %Y')}"
        else:
            title = start_date.strftime('%b %d, %Y')

    if not title:
        messages.error(request, "Option title is required.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    cost_per_night, err1 = _parse_decimal(request.POST.get('cost_per_night'))
    total_cost, err2 = _parse_decimal(request.POST.get('total_cost'))
    if err1 or err2:
        messages.error(request, err1 or err2)
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    PollOption.objects.create(
        potential_trip=ptrip,
        section=section,
        title=title[:150],
        subtitle=request.POST.get('subtitle', '').strip()[:150] or None,
        item_subtype=request.POST.get('item_subtype', '').strip()[:50] or None,
        start_date=start_date,
        end_date=end_date,
        location=request.POST.get('location', '').strip()[:255] or None,
        link=request.POST.get('link', '').strip() or None,
        cost_per_night=cost_per_night,
        total_cost=total_cost,
        currency=request.POST.get('currency', ptrip.currency or 'USD').strip()[:3] or 'USD',
        additional_notes=request.POST.get('additional_notes', '').strip() or None,
        added_by_user=current_user,
    )

    # Auto-enable the section if organizer adds an option to it
    toggle_field = SECTION_META[section]['toggle_field']
    if not getattr(ptrip, toggle_field):
        setattr(ptrip, toggle_field, True)
        ptrip.save(update_fields=[toggle_field, 'updated_at'])

    messages.success(request, f"Added '{title}' to {SECTION_META[section]['label']}.")
    return redirect(f"{reverse('core:potential_trip_workspace', args=[ptrip.id])}#section-{SECTION_META[section]['slug']}")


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
    if not title:
        messages.error(request, "Option title cannot be empty.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    start_date = parse_date(request.POST.get('start_date', '').strip()) if request.POST.get('start_date') else None
    end_date = parse_date(request.POST.get('end_date', '').strip()) if request.POST.get('end_date') else None
    if start_date and end_date and end_date < start_date:
        messages.error(request, "End date cannot be before start date.")
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    cost_per_night, err1 = _parse_decimal(request.POST.get('cost_per_night'))
    total_cost, err2 = _parse_decimal(request.POST.get('total_cost'))
    if err1 or err2:
        messages.error(request, err1 or err2)
        return redirect('core:potential_trip_workspace', ptrip_id=ptrip.id)

    option.title = title[:150]
    option.subtitle = request.POST.get('subtitle', '').strip()[:150] or None
    option.item_subtype = request.POST.get('item_subtype', '').strip()[:50] or None
    option.start_date = start_date
    option.end_date = end_date
    option.location = request.POST.get('location', '').strip()[:255] or None
    option.link = request.POST.get('link', '').strip() or None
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
        location = ptrip.locked_place_option.title if ptrip.locked_place_option else "Location TBD"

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
    Never exposes private TripSpace data even after conversion.
    """
    ptrip = get_object_or_404(
        PotentialTrip.objects.select_related('created_by', 'locked_date_option', 'locked_place_option', 'converted_trip'),
        share_token=share_token
    )
    current_user = get_current_user(request)
    participant = _get_guest_participant(request, ptrip, current_user=current_user)

    ctx = _build_poll_context(ptrip, active_participant=participant)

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
            f"{reverse('core:public_poll', args=[ptrip.share_token])}?edit={participant.edit_token}"
        )

    ctx.update({
        'current_user': current_user,
        'participant': participant,
        'edit_link': edit_link,
        'saved': request.GET.get('saved') == '1',
        'can_view_converted_trip': can_view_converted_trip,
    })

    response = render(request, 'public_potential_trip.html', ctx)
    # Persist cookie if visitor arrived via ?edit=<token>
    if participant and request.GET.get('edit'):
        _attach_participant_cookie(response, ptrip, participant)
    return response


@require_POST
def public_poll_submit_view(request, share_token):
    """
    Submits or updates votes (and optional constraints) from a non-user or logged-in user.
    Supports both full-form POST and instant AJAX single-vote toggle.
    """
    ptrip = get_object_or_404(PotentialTrip, share_token=share_token)
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    if not ptrip.is_open:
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
    rate_key = f"poll_vote_rl:{ptrip.id}:{get_client_ip(request)}"
    if is_rate_limited(rate_key, max_attempts=120):
        if is_ajax:
            return JsonResponse({'error': 'Too many requests. Please slow down.'}, status=429)
        messages.error(request, "Too many requests. Please wait a moment and try again.")
        return redirect('core:public_poll', share_token=share_token)
    increment_rate_limit(rate_key, window_seconds=300)

    current_user = get_current_user(request)
    participant = _get_guest_participant(request, ptrip, current_user=current_user)

    display_name = request.POST.get('display_name', '').strip()
    email = request.POST.get('email', '').strip() or None

    if participant is None:
        if not display_name and current_user:
            display_name = current_user.full_name or current_user.handle
        if not display_name:
            if is_ajax:
                return JsonResponse({'error': 'Please enter your name first to vote.'}, status=400)
            messages.error(request, "Please enter your name so the group knows who voted.")
            return redirect('core:public_poll', share_token=share_token)

        participant = PollParticipant.objects.create(
            potential_trip=ptrip,
            user=current_user if current_user else None,
            display_name=display_name[:100],
            email=email or (current_user.email if current_user else None),
        )
    else:
        changed = False
        if display_name and display_name != participant.display_name:
            participant.display_name = display_name[:100]
            changed = True
        if email is not None and email != participant.email:
            participant.email = email
            changed = True
        if changed:
            participant.save(update_fields=['display_name', 'email', 'updated_at'])

    # Handle single-option AJAX toggle OR full-form batch vote submission
    single_option_id = request.POST.get('option_id', '').strip()
    single_value = request.POST.get('vote_value', '').strip().upper()

    if single_option_id:
        option = get_object_or_404(PollOption, id=single_option_id, potential_trip=ptrip)
        valid_values = PollVote.VALID_BY_SECTION.get(option.section, set())
        if single_value == 'CLEAR' or not single_value:
            PollVote.objects.filter(option=option, participant=participant).delete()
            new_value = ''
        elif single_value in valid_values:
            existing = PollVote.objects.filter(option=option, participant=participant).first()
            if existing and existing.value == single_value and request.POST.get('toggle') == '1':
                existing.delete()
                new_value = ''
            else:
                PollVote.objects.update_or_create(
                    option=option,
                    participant=participant,
                    defaults={'value': single_value}
                )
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
            return _attach_participant_cookie(resp, ptrip, participant)

        resp = redirect(f"{reverse('core:public_poll', args=[share_token])}?saved=1")
        return _attach_participant_cookie(resp, ptrip, participant)

    # Full-form submission: process all vote_<uuid> fields + optional constraints
    options_by_id = {str(o.id): o for o in ptrip.options.all()}
    for key, val in request.POST.items():
        if not key.startswith('vote_'):
            continue
        opt_id = key[len('vote_'):]
        opt = options_by_id.get(opt_id)
        if not opt:
            continue
        cleaned_val = val.strip().upper()
        if not cleaned_val:
            continue
        if cleaned_val in PollVote.VALID_BY_SECTION.get(opt.section, set()):
            PollVote.objects.update_or_create(
                option=opt,
                participant=participant,
                defaults={'value': cleaned_val}
            )

    if ptrip.enable_constraints:
        pref_len = request.POST.get('preferred_length', '').strip()[:100]
        travel_tol = request.POST.get('travel_time_tolerance', '').strip()[:100]
        c_notes = request.POST.get('constraint_notes', '').strip()
        if 'preferred_length' in request.POST:
            participant.preferred_length = pref_len or None
        if 'travel_time_tolerance' in request.POST:
            participant.travel_time_tolerance = travel_tol or None
        if 'constraint_notes' in request.POST:
            participant.constraint_notes = c_notes or None
        participant.save(update_fields=['preferred_length', 'travel_time_tolerance', 'constraint_notes', 'updated_at'])

    messages.success(request, f"Thanks, {participant.display_name}! Your responses have been saved.")
    resp = redirect(f"{reverse('core:public_poll', args=[share_token])}?saved=1")
    return _attach_participant_cookie(resp, ptrip, participant)


@require_POST
def public_poll_comment_view(request, share_token):
    """Non-user or logged-in user posts a comment on an option or general poll thread."""
    ptrip = get_object_or_404(PotentialTrip, share_token=share_token)
    if not ptrip.is_open:
        messages.error(request, "This poll is closed for new comments.")
        return redirect('core:public_poll', share_token=share_token)

    if request.POST.get('website_url'):
        return redirect('core:public_poll', share_token=share_token)

    body = request.POST.get('body', '').strip()
    if not body:
        messages.error(request, "Please write a comment before posting.")
        return redirect('core:public_poll', share_token=share_token)

    current_user = get_current_user(request)
    participant = _get_guest_participant(request, ptrip, current_user=current_user)
    display_name = request.POST.get('display_name', '').strip()

    if participant is None:
        if not display_name and current_user:
            display_name = current_user.full_name or current_user.handle
        if not display_name:
            messages.error(request, "Please include your name to post a comment.")
            return redirect('core:public_poll', share_token=share_token)
        participant = PollParticipant.objects.create(
            potential_trip=ptrip,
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
        option=option,
        participant=participant,
        author_user=current_user if current_user else None,
        author_name=participant.display_name,
        body=body,
    )

    messages.success(request, "Comment added!")
    anchor = f"#option-{option.id}" if option else "#general-discussion"
    resp = redirect(f"{reverse('core:public_poll', args=[share_token])}{anchor}")
    return _attach_participant_cookie(resp, ptrip, participant)


@require_POST
def public_poll_suggest_option_view(request, share_token):
    """Allows non-users to suggest an option (including cost_per_night, total_cost, additional_notes) when enabled."""
    ptrip = get_object_or_404(PotentialTrip, share_token=share_token)
    if not ptrip.is_open or not ptrip.allow_guest_options:
        messages.error(request, "Guest suggestions are not enabled on this poll.")
        return redirect('core:public_poll', share_token=share_token)

    if request.POST.get('website_url'):
        return redirect('core:public_poll', share_token=share_token)

    section = request.POST.get('section', '').strip().upper()
    if section not in SECTION_META or not ptrip.is_section_enabled(section):
        messages.error(request, "That section is not open for suggestions.")
        return redirect('core:public_poll', share_token=share_token)

    current_user = get_current_user(request)
    participant = _get_guest_participant(request, ptrip, current_user=current_user)
    display_name = request.POST.get('display_name', '').strip()

    if participant is None:
        if not display_name and current_user:
            display_name = current_user.full_name or current_user.handle
        if not display_name:
            messages.error(request, "Please enter your name to suggest an option.")
            return redirect('core:public_poll', share_token=share_token)
        participant = PollParticipant.objects.create(
            potential_trip=ptrip,
            user=current_user if current_user else None,
            display_name=display_name[:100],
            email=current_user.email if current_user else None,
        )

    title = request.POST.get('title', '').strip()
    start_date = parse_date(request.POST.get('start_date', '').strip()) if request.POST.get('start_date') else None
    end_date = parse_date(request.POST.get('end_date', '').strip()) if request.POST.get('end_date') else None
    if start_date and end_date and end_date < start_date:
        messages.error(request, "End date cannot be before start date.")
        return redirect('core:public_poll', share_token=share_token)

    if not title and section == 'DATE' and start_date:
        title = f"{start_date.strftime('%b %d')} – {end_date.strftime('%b %d, %Y')}" if end_date else start_date.strftime('%b %d, %Y')

    if not title:
        messages.error(request, "Please provide a title for your suggestion.")
        return redirect('core:public_poll', share_token=share_token)

    cost_per_night, err1 = _parse_decimal(request.POST.get('cost_per_night'))
    total_cost, err2 = _parse_decimal(request.POST.get('total_cost'))
    if err1 or err2:
        messages.error(request, err1 or err2)
        return redirect('core:public_poll', share_token=share_token)

    opt = PollOption.objects.create(
        potential_trip=ptrip,
        section=section,
        title=title[:150],
        subtitle=request.POST.get('subtitle', '').strip()[:150] or None,
        item_subtype=request.POST.get('item_subtype', '').strip()[:50] or None,
        start_date=start_date,
        end_date=end_date,
        location=request.POST.get('location', '').strip()[:255] or None,
        link=request.POST.get('link', '').strip() or None,
        cost_per_night=cost_per_night,
        total_cost=total_cost,
        currency=ptrip.currency or 'USD',
        additional_notes=request.POST.get('additional_notes', '').strip() or None,
        added_by_user=current_user if current_user else None,
        added_by_participant=participant,
    )

    # Auto-cast a positive vote from the person who suggested it
    default_vote = {'DATE': 'WORKS', 'PLACE': 'LOVE'}.get(section, 'UP')
    PollVote.objects.update_or_create(
        option=opt,
        participant=participant,
        defaults={'value': default_vote}
    )

    messages.success(request, f"Added your suggestion '{opt.title}'!")
    resp = redirect(f"{reverse('core:public_poll', args=[share_token])}#option-{opt.id}")
    return _attach_participant_cookie(resp, ptrip, participant)


@require_POST
def public_poll_switch_guest_view(request, share_token):
    """Clears the signed guest cookie so another person on the same device can vote."""
    ptrip = get_object_or_404(PotentialTrip, share_token=share_token)
    resp = redirect('core:public_poll', share_token=share_token)
    resp.delete_cookie(_poll_cookie_name(ptrip.id))
    messages.info(request, "Switched to a new guest ballot.")
    return resp
