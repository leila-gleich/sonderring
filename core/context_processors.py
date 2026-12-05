from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from core.models import UserProfile, Trip, PotentialTrip, order_current_and_upcoming_trips


def auth_feature_flags(request):
    """
    Exposes authentication/OAuth feature flags and global navbar context
    (active TripSpaces dropdown items, active Potential Trips count, & current year).
    """
    nav_active_trips = Trip.objects.none()
    nav_potential_trips_count = 0
    user_id = request.session.get('user_id')
    if user_id:
        user = UserProfile.objects.filter(id=user_id, is_active=True).first()
        if user:
            user_trips = Trip.objects.filter(
                Q(created_by=user) | Q(members__user=user)
            ).distinct()
            nav_active_trips = order_current_and_upcoming_trips(user_trips)
            nav_potential_trips_count = PotentialTrip.objects.filter(
                created_by=user,
                status__in=['POLLING', 'DATES_LOCKED']
            ).count()

    app_env = getattr(settings, 'APP_ENV', 'local').strip().lower()
    is_staging = getattr(settings, 'IS_STAGING', False) or app_env == 'staging'

    return {
        'ENABLE_GOOGLE_OAUTH': getattr(settings, 'ENABLE_GOOGLE_OAUTH', False),
        'ENABLE_DEMO_SWITCHER': getattr(settings, 'ENABLE_DEMO_SWITCHER', False),
        'APP_ENV': app_env,
        'IS_STAGING': is_staging,
        'IS_BETA': getattr(settings, 'IS_BETA', True),
        'nav_active_trips': nav_active_trips,
        'nav_potential_trips_count': nav_potential_trips_count,
        'now_year': timezone.now().year,
    }
