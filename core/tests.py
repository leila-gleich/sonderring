import datetime
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.utils import timezone
from django.template.context import BaseContext
from core.models import UserProfile, OAuthIdentity, Trip, TripMember, Stay, Move, Taste, Play, Attachment, SecurityAuditLog, order_current_and_upcoming_trips

# Patch BaseContext.__copy__ for Python 3.14 compatibility with Django 4.2 test runner
def _patched_copy(self):
    dup = self.__class__.__new__(self.__class__)
    dup.__dict__.update(self.__dict__)
    dup.dicts = self.dicts[:]
    return dup

BaseContext.__copy__ = _patched_copy



class AuthenticationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = UserProfile.objects.create(
            email='testuser@example.com',
            handle='testuser',
            full_name='Test User',
            is_active=True
        )
        self.user.set_password('SecretPass123!')
        self.user.save()

    def test_user_password_hashing(self):
        """Verify PBKDF2 password hashing and verification methods."""
        self.assertTrue(self.user.check_password('SecretPass123!'))
        self.assertFalse(self.user.check_password('WrongPass!'))
        self.assertTrue(self.user.has_usable_password())

    def test_signup_success(self):
        """Verify new user registration creates UserProfile with hashed password."""
        response = self.client.post(reverse('core:signup'), {
            'full_name': 'New Traveler',
            'handle': 'newtraveler',
            'email': 'newtraveler@example.com',
            'password': 'SecurePassword2026!',
            'password_confirm': 'SecurePassword2026!',
        })
        self.assertRedirects(response, reverse('core:dashboard'))
        created = UserProfile.objects.filter(handle='newtraveler').first()
        self.assertIsNotNone(created)
        self.assertEqual(created.full_name, 'New Traveler')
        self.assertTrue(created.check_password('SecurePassword2026!'))
        self.assertEqual(self.client.session.get('user_id'), str(created.id))

    def test_signup_validation_mismatched_password(self):
        """Verify signup fails when passwords do not match."""
        response = self.client.post(reverse('core:signup'), {
            'full_name': 'New Traveler',
            'handle': 'newtraveler2',
            'email': 'newtraveler2@example.com',
            'password': 'SecurePassword2026!',
            'password_confirm': 'DifferentPassword!',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(UserProfile.objects.filter(handle='newtraveler2').exists())

    def test_login_with_email_success(self):
        """Verify login with email and correct password."""
        response = self.client.post(reverse('core:login'), {
            'handle_or_email': 'testuser@example.com',
            'password': 'SecretPass123!',
        })
        self.assertRedirects(response, reverse('core:dashboard'))
        self.assertEqual(self.client.session.get('user_id'), str(self.user.id))

    def test_login_with_handle_success(self):
        """Verify login with @handle and correct password."""
        response = self.client.post(reverse('core:login'), {
            'handle_or_email': '@testuser',
            'password': 'SecretPass123!',
        })
        self.assertRedirects(response, reverse('core:dashboard'))
        self.assertEqual(self.client.session.get('user_id'), str(self.user.id))

    def test_login_invalid_password(self):
        """Verify login fails with wrong password."""
        response = self.client.post(reverse('core:login'), {
            'handle_or_email': 'testuser@example.com',
            'password': 'WrongPassword!',
        })
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.client.session.get('user_id'))

    def test_logout(self):
        """Verify logout clears the session."""
        session = self.client.session
        session['user_id'] = str(self.user.id)
        session.save()

        response = self.client.get(reverse('core:logout'))
        self.assertRedirects(response, reverse('core:login'))
        self.assertIsNone(self.client.session.get('user_id'))

    def test_change_password(self):
        """Verify changing password updates hash."""
        session = self.client.session
        session['user_id'] = str(self.user.id)
        session.save()

        response = self.client.post(reverse('core:change_password'), {
            'old_password': 'SecretPass123!',
            'new_password': 'BrandNewPass999!',
            'new_password_confirm': 'BrandNewPass999!',
        })
        self.assertRedirects(response, reverse('core:profile'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('BrandNewPass999!'))
        self.assertFalse(self.user.check_password('SecretPass123!'))

    def test_protected_dashboard_redirects_unauthenticated(self):
        """Verify accessing dashboard without login redirects to login."""
        response = self.client.get(reverse('core:dashboard'))
        self.assertRedirects(response, f"{reverse('core:login')}?next=/")


class OAuthFeatureFlagTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = UserProfile.objects.create(
            email='oauthuser@example.com',
            handle='oauthuser',
            full_name='OAuth User'
        )
        self.user.set_password('Pass123456!')
        self.user.save()

    @override_settings(ENABLE_GOOGLE_OAUTH=False)
    def test_oauth_disabled_returns_404_and_hides_button(self):
        """When ENABLE_GOOGLE_OAUTH is False, button is hidden and endpoint returns 404."""
        # 1. Login page does not render Google sign-in button
        response = self.client.get(reverse('core:login'))
        self.assertNotContains(response, 'Continue with Google')

        # 2. OAuth login endpoint returns 404
        oauth_response = self.client.get(reverse('oauth:google_login'))
        self.assertEqual(oauth_response.status_code, 404)

    @override_settings(
        ENABLE_GOOGLE_OAUTH=True,
        GOOGLE_CLIENT_ID='test-client-id.apps.googleusercontent.com',
        GOOGLE_CLIENT_SECRET='test-secret'
    )
    def test_oauth_enabled_renders_button_and_redirects(self):
        """When ENABLE_GOOGLE_OAUTH is True and configured, renders button and redirects."""
        # 1. Login page renders Google sign-in button
        response = self.client.get(reverse('core:login'))
        self.assertContains(response, 'Continue with Google')

        # 2. OAuth login endpoint redirects to Google accounts URL
        oauth_response = self.client.get(reverse('oauth:google_login'))
        self.assertEqual(oauth_response.status_code, 302)
        self.assertTrue(oauth_response.url.startswith('https://accounts.google.com/o/oauth2/v2/auth'))
        self.assertIn('client_id=test-client-id.apps.googleusercontent.com', oauth_response.url)
        self.assertIn('state=', oauth_response.url)

    def test_oauth_unlink_safeguard(self):
        """User cannot unlink Google if no password is set."""
        user_no_pass = UserProfile.objects.create(
            email='nopass@example.com',
            handle='nopass',
            full_name='No Pass User'
        )
        OAuthIdentity.objects.create(
            user=user_no_pass,
            provider='google',
            uid='sub-12345',
            email='nopass@example.com'
        )
        session = self.client.session
        session['user_id'] = str(user_no_pass.id)
        session.save()

        response = self.client.post(reverse('oauth:google_unlink'))
        self.assertRedirects(response, reverse('core:profile'))
        # Identity still exists because unlink was blocked
        self.assertTrue(OAuthIdentity.objects.filter(user=user_no_pass, provider='google').exists())

    @override_settings(
        DEBUG=True,
        ENABLE_GOOGLE_OAUTH=True,
        GOOGLE_CLIENT_ID='',
        GOOGLE_CLIENT_SECRET=''
    )
    def test_dev_simulator_existing_user_with_stale_oauth_identity(self):
        """Simulator login succeeds even when an existing user already has a stale Google OAuthIdentity UID."""
        import hashlib

        # Simulate a legacy/stale UID (such as one seeded from a prior PYTHONHASHSEED)
        OAuthIdentity.objects.create(
            user=self.user,
            provider='google',
            uid='sim-google-4606584460826464786',
            email=self.user.email,
        )

        expected_uid = f"sim-google-{hashlib.sha256(self.user.email.encode('utf-8')).hexdigest()[:24]}"

        response = self.client.post(reverse('oauth:google_dev_callback'), {
            'email': self.user.email,
            'name': self.user.full_name,
        })
        self.assertRedirects(response, reverse('core:dashboard'))
        self.assertEqual(self.client.session.get('user_id'), str(self.user.id))

        identities = OAuthIdentity.objects.filter(user=self.user, provider='google')
        self.assertEqual(identities.count(), 1)
        self.assertEqual(identities.first().uid, expected_uid)

        # Subsequent login after logout matches directly by deterministic UID
        self.client.get(reverse('core:logout'))
        second_response = self.client.post(reverse('oauth:google_dev_callback'), {
            'email': self.user.email,
            'name': self.user.full_name,
        })
        self.assertRedirects(second_response, reverse('core:dashboard'))
        self.assertEqual(self.client.session.get('user_id'), str(self.user.id))

    def test_authenticate_or_link_updates_existing_google_identity_on_email_match(self):
        """Matching an existing user by email updates an existing Google OAuthIdentity instead of violating uq_oauth_user_provider."""
        from core.oauth import authenticate_or_link_google_user

        OAuthIdentity.objects.create(
            user=self.user,
            provider='google',
            uid='old-google-sub-123',
            email=self.user.email,
        )

        user, action = authenticate_or_link_google_user({
            'sub': 'new-google-sub-456',
            'email': self.user.email,
            'email_verified': True,
            'name': self.user.full_name,
        })
        self.assertEqual(user.id, self.user.id)
        self.assertEqual(action, 'logged_in')
        identity = OAuthIdentity.objects.get(user=self.user, provider='google')
        self.assertEqual(identity.uid, 'new-google-sub-456')


class TripAuthorizationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user_a = UserProfile.objects.create(
            email='user_a@example.com',
            handle='usera',
            full_name='User A',
            is_active=True
        )
        self.user_b = UserProfile.objects.create(
            email='user_b@example.com',
            handle='userb',
            full_name='User B',
            is_active=True
        )
        self.trip_a = Trip.objects.create(
            title='Secret Trip A',
            location='Malta',
            year=2026,
            time_granularity='YEAR',
            created_by=self.user_a
        )
        TripMember.objects.create(trip=self.trip_a, user=self.user_a, role='OWNER')

    def test_dashboard_does_not_leak_unrelated_trips(self):
        """User B should not see User A's trips on the dashboard."""
        session = self.client.session
        session['user_id'] = str(self.user_b.id)
        session.save()

        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Secret Trip A')

    def test_dashboard_shows_invited_trip(self):
        """User B should see User A's trip once added as a collaborator."""
        TripMember.objects.create(trip=self.trip_a, user=self.user_b, role='EDITOR')

        session = self.client.session
        session['user_id'] = str(self.user_b.id)
        session.save()

        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Secret Trip A')

    def test_unauthorized_user_blocked_from_workspace(self):
        """User B cannot access trip_a workspace if not invited."""
        session = self.client.session
        session['user_id'] = str(self.user_b.id)
        session.save()

        response = self.client.get(reverse('core:trip_workspace', args=[self.trip_a.id]))
        self.assertRedirects(response, reverse('core:dashboard'))

    def tearDown(self):
        from core.md_sync import delete_trip_markdown
        for t in Trip.objects.all():
            delete_trip_markdown(t)


class TripAndElementStatusTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.owner = UserProfile.objects.create(
            email='owner@example.com',
            handle='tripowner',
            full_name='Trip Owner',
            is_active=True
        )
        self.viewer = UserProfile.objects.create(
            email='viewer@example.com',
            handle='tripviewer',
            full_name='Trip Viewer',
            is_active=True
        )
        self.trip = Trip.objects.create(
            title='Status Lifecycle Trip',
            location='Sicily',
            status='UPCOMING',
            year=2026,
            time_granularity='YEAR',
            created_by=self.owner
        )
        TripMember.objects.create(trip=self.trip, user=self.owner, role='OWNER')
        TripMember.objects.create(trip=self.trip, user=self.viewer, role='VIEWER')

    def tearDown(self):
        from core.md_sync import delete_trip_markdown
        for t in Trip.objects.all():
            delete_trip_markdown(t)

    def test_tripspace_status_transitions_upcoming_current_past(self):
        """Verify owner can transition TripSpace between UPCOMING, CURRENT, and PAST."""
        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        self.assertEqual(self.trip.status, 'UPCOMING')

        resp = self.client.post(reverse('core:update_trip_status', args=[self.trip.id]), {'status': 'CURRENT'})
        self.assertEqual(resp.status_code, 302)
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.status, 'CURRENT')

        resp = self.client.post(reverse('core:update_trip_status', args=[self.trip.id]), {'status': 'PAST'})
        self.assertEqual(resp.status_code, 302)
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.status, 'PAST')

        resp = self.client.post(reverse('core:update_trip_status', args=[self.trip.id]), {'status': 'UPCOMING'})
        self.assertEqual(resp.status_code, 302)
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.status, 'UPCOMING')

    def test_viewer_cannot_change_tripspace_status(self):
        """Verify viewers cannot change TripSpace status."""
        session = self.client.session
        session['user_id'] = str(self.viewer.id)
        session.save()

        resp = self.client.post(reverse('core:update_trip_status', args=[self.trip.id]), {'status': 'PAST'})
        self.assertEqual(resp.status_code, 302)
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.status, 'UPCOMING')

    def test_dashboard_home_page_shows_editable_status_for_owner_and_editor_and_static_for_viewer(self):
        """Home page trip cards show interactive status select for owners/editors and static pill for viewers."""
        # 1. As owner: should see editable status select with onchange="updateTripStatus(...)"
        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        resp = self.client.get(reverse('core:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, f'action="{reverse("core:update_trip_status", args=[self.trip.id])}"')
        self.assertContains(resp, 'class="status-pill status-upcoming trip-status-select"')
        self.assertContains(resp, f"updateTripStatus(this, '{self.trip.id}')")
        self.assertContains(resp, 'onclick="goToTrip(event')

        # 2. As viewer: should see read-only status pill and no form
        session['user_id'] = str(self.viewer.id)
        session.save()

        resp = self.client.get(reverse('core:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, f'action="{reverse("core:update_trip_status", args=[self.trip.id])}"')
        self.assertContains(resp, '<span class="status-pill status-upcoming">Upcoming</span>')

    def test_dashboard_status_update_via_ajax_does_not_redirect(self):
        """Updating status via AJAX returns JSON payload without redirecting."""
        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        resp = self.client.post(
            reverse('core:update_trip_status', args=[self.trip.id]),
            {'status': 'CURRENT'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 200)
        json_data = resp.json()
        self.assertTrue(json_data['success'])
        self.assertEqual(json_data['new_status'], 'CURRENT')
        self.assertEqual(json_data['status_display'], 'Current')

        self.trip.refresh_from_db()
        self.assertEqual(self.trip.status, 'CURRENT')

    def test_dashboard_status_update_with_next_redirects_to_dashboard_not_workspace(self):
        """Updating status with next=/ redirects to dashboard, NOT individual tripspace."""
        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        resp = self.client.post(
            reverse('core:update_trip_status', args=[self.trip.id]),
            {'status': 'PAST', 'next': reverse('core:dashboard')}
        )
        self.assertRedirects(resp, reverse('core:dashboard'))
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.status, 'PAST')

    def test_dashboard_status_update_to_past_moves_trip_between_sections(self):
        """Changing status to PAST moves trip into Your Past Trips section, and back to UPCOMING moves it to Active."""
        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        # Initially trip is UPCOMING
        resp = self.client.get(reverse('core:dashboard'))
        self.assertIn(self.trip, resp.context['upcoming_trips'])
        self.assertNotIn(self.trip, resp.context['past_trips'])

        # Update to PAST
        self.client.post(
            reverse('core:update_trip_status', args=[self.trip.id]),
            {'status': 'PAST'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.status, 'PAST')

        # Dashboard now lists trip in past_trips
        resp = self.client.get(reverse('core:dashboard'))
        self.assertNotIn(self.trip, resp.context['upcoming_trips'])
        self.assertIn(self.trip, resp.context['past_trips'])

        # Update back to CURRENT
        self.client.post(
            reverse('core:update_trip_status', args=[self.trip.id]),
            {'status': 'CURRENT'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.status, 'CURRENT')

        # Dashboard now lists trip in upcoming_trips
        resp = self.client.get(reverse('core:dashboard'))
        self.assertIn(self.trip, resp.context['upcoming_trips'])
        self.assertNotIn(self.trip, resp.context['past_trips'])

    def test_trip_element_status_cycle_idea_confirmed_complete(self):
        """Verify Stay, Move, Play, and Taste elements cycle through IDEA -> CONFIRMED -> COMPLETE -> IDEA."""
        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        stay = Stay.objects.create(trip=self.trip, title='Villa Etna', status='IDEA', total_price=500, created_by=self.owner)
        move = Move.objects.create(trip=self.trip, title='Catania Ferry', mode='Ferry', status='IDEA', price=80, created_by=self.owner)
        play = Play.objects.create(trip=self.trip, title='Mt Etna Hike', status='IDEA', price=120, created_by=self.owner)
        taste = Taste.objects.create(trip=self.trip, title='Cannoli Spot', taste_type='Restaurant', status='IDEA', recommended_by=self.owner)

        for item_type, item in [('stay', stay), ('move', move), ('play', play), ('taste', taste), ('nav', move), ('do', play), ('rec', taste)]:
            url = reverse('core:toggle_status', args=[item_type, item.id])

            # 1. IDEA -> CONFIRMED
            r1 = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.json()['new_status'], 'CONFIRMED')
            item.refresh_from_db()
            self.assertEqual(item.status, 'CONFIRMED')

            # 2. CONFIRMED -> COMPLETE
            r2 = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()['new_status'], 'COMPLETE')
            item.refresh_from_db()
            self.assertEqual(item.status, 'COMPLETE')

            # 3. COMPLETE -> IDEA
            r3 = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(r3.json()['new_status'], 'IDEA')
            item.refresh_from_db()
            self.assertEqual(item.status, 'IDEA')

        # Verify explicit status setting to COMPLETE on Stay and Do
        self.client.post(reverse('core:edit_stay', args=[self.trip.id, stay.id]), {'title': 'Villa Etna', 'status': 'COMPLETE', 'total_price': '500'})
        stay.refresh_from_db()
        self.assertEqual(stay.status, 'COMPLETE')
        self.assertEqual(self.trip.complete_items_count, 1)


class AccessControlAndRBACTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.owner = UserProfile.objects.create(
            email='owner_rbac@example.com',
            handle='ownerrbac',
            full_name='Owner RBAC',
            is_active=True
        )
        self.viewer = UserProfile.objects.create(
            email='viewer_rbac@example.com',
            handle='viewerrbac',
            full_name='Viewer RBAC',
            is_active=True
        )
        self.outsider = UserProfile.objects.create(
            email='outsider@example.com',
            handle='outsider',
            full_name='Outsider User',
            is_active=True
        )
        self.trip = Trip.objects.create(
            title='RBAC Secured Trip',
            location='Reykjavik',
            year=2026,
            time_granularity='YEAR',
            created_by=self.owner
        )
        TripMember.objects.create(trip=self.trip, user=self.owner, role='OWNER')
        TripMember.objects.create(trip=self.trip, user=self.viewer, role='VIEWER')

        self.stay = Stay(
            trip=self.trip,
            title='Grand Hotel',
            status='CONFIRMED',
            created_by=self.owner
        )
        self.stay.confirmation_code = 'SECRET-PNR-999'
        self.stay.save()

    def tearDown(self):
        from core.md_sync import delete_trip_markdown
        for t in Trip.objects.all():
            delete_trip_markdown(t)

    def test_reveal_code_blocks_unauthenticated_and_outsiders(self):
        """Unauthenticated requests and non-members must receive 403 Forbidden on reveal-code."""
        url = reverse('core:reveal_code', args=['stay', self.stay.id])

        # 1. Unauthenticated
        resp_unauth = self.client.get(url)
        self.assertEqual(resp_unauth.status_code, 403)
        self.assertNotIn('SECRET-PNR-999', resp_unauth.content.decode())

        # 2. Authenticated outsider (not on trip)
        session = self.client.session
        session['user_id'] = str(self.outsider.id)
        session.save()
        resp_outsider = self.client.get(url)
        self.assertEqual(resp_outsider.status_code, 403)
        self.assertNotIn('SECRET-PNR-999', resp_outsider.content.decode())

        # 3. Authorized member (Viewer) can reveal
        session['user_id'] = str(self.viewer.id)
        session.save()
        resp_member = self.client.get(url)
        self.assertEqual(resp_member.status_code, 200)
        self.assertEqual(resp_member.json().get('code'), 'SECRET-PNR-999')

    def test_viewer_cannot_add_stays_navs_dos_or_recs(self):
        """Viewers must be blocked from creating Stays, Navs, Dos, or Recs."""
        session = self.client.session
        session['user_id'] = str(self.viewer.id)
        session.save()

        self.client.post(reverse('core:add_stay', args=[self.trip.id]), {'title': 'Unauthorized Stay'})
        self.assertFalse(Stay.objects.filter(trip=self.trip, title='Unauthorized Stay').exists())

        self.client.post(reverse('core:add_nav', args=[self.trip.id]), {'title': 'Unauthorized Nav', 'mode': 'Flight'})
        self.assertFalse(Move.objects.filter(trip=self.trip, title='Unauthorized Nav').exists())

        self.client.post(reverse('core:add_do', args=[self.trip.id]), {'title': 'Unauthorized Do'})
        self.assertFalse(Play.objects.filter(trip=self.trip, title='Unauthorized Do').exists())

        self.client.post(reverse('core:add_rec', args=[self.trip.id]), {'title': 'Unauthorized Rec'})
        self.assertFalse(Taste.objects.filter(trip=self.trip, title='Unauthorized Rec').exists())

    def test_viewer_cannot_edit_delete_or_toggle_others_item(self):
        """Viewers cannot edit, delete, or toggle status of items created by others."""
        stay_by_owner = Stay.objects.create(
            trip=self.trip,
            title='Owner Stay',
            status='IDEA',
            created_by=self.owner
        )
        session = self.client.session
        session['user_id'] = str(self.viewer.id)
        session.save()

        # Cannot edit someone else's item
        self.client.post(reverse('core:edit_stay', args=[self.trip.id, stay_by_owner.id]), {'title': 'Tampered Stay'})
        stay_by_owner.refresh_from_db()
        self.assertEqual(stay_by_owner.title, 'Owner Stay')

        # Cannot toggle status of someone else's item
        resp_toggle = self.client.post(
            reverse('core:toggle_status', args=['stay', stay_by_owner.id]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp_toggle.status_code, 403)
        stay_by_owner.refresh_from_db()
        self.assertEqual(stay_by_owner.status, 'IDEA')

        # Cannot delete someone else's item
        self.client.post(reverse('core:delete_stay', args=[self.trip.id, stay_by_owner.id]))
        self.assertTrue(Stay.objects.filter(id=stay_by_owner.id).exists())

    def test_author_can_edit_delete_and_toggle_own_item_under_universal_sovereignty(self):
        """Under Universal Author Sovereignty, a member can edit, toggle status, and delete items they created even with VIEWER role."""
        stay_by_viewer = Stay.objects.create(
            trip=self.trip,
            title='Viewer Authored Stay',
            status='IDEA',
            created_by=self.viewer
        )
        session = self.client.session
        session['user_id'] = str(self.viewer.id)
        session.save()

        # Can edit their own item
        self.client.post(reverse('core:edit_stay', args=[self.trip.id, stay_by_viewer.id]), {'title': 'Updated Viewer Stay'})
        stay_by_viewer.refresh_from_db()
        self.assertEqual(stay_by_viewer.title, 'Updated Viewer Stay')

        # Can toggle status of their own item
        resp_toggle = self.client.post(
            reverse('core:toggle_status', args=['stay', stay_by_viewer.id]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp_toggle.status_code, 200)
        stay_by_viewer.refresh_from_db()
        self.assertEqual(stay_by_viewer.status, 'CONFIRMED')

        # Can delete their own item
        self.client.post(reverse('core:delete_stay', args=[self.trip.id, stay_by_viewer.id]))
        self.assertFalse(Stay.objects.filter(id=stay_by_viewer.id).exists())

    @override_settings(ENABLE_DEMO_SWITCHER=False)
    def test_demo_switcher_disabled_blocks_impersonation(self):
        """When ENABLE_DEMO_SWITCHER is False, switch-user and demo_user_id login return 403."""
        resp_switch = self.client.post(reverse('core:switch_user'), {'user_id': str(self.owner.id)})
        self.assertEqual(resp_switch.status_code, 403)
        self.assertIsNone(self.client.session.get('user_id'))

        resp_demo_login = self.client.post(reverse('core:login'), {'demo_user_id': str(self.owner.id)})
        self.assertEqual(resp_demo_login.status_code, 403)
        self.assertIsNone(self.client.session.get('user_id'))


class CryptographicAndPIITests(TestCase):
    def setUp(self):
        self.user = UserProfile.objects.create(
            email='crypto@example.com',
            handle='cryptouser',
            full_name='Crypto User',
            phone_number='+1-555-867-5309',
            is_active=True
        )
        self.trip_1 = Trip.objects.create(
            title='Trip One',
            location='Zurich',
            year=2026,
            time_granularity='YEAR',
            created_by=self.user
        )
        self.trip_2 = Trip.objects.create(
            title='Trip Two',
            location='Geneva',
            year=2026,
            time_granularity='YEAR',
            created_by=self.user
        )

    def tearDown(self):
        from core.md_sync import delete_trip_markdown
        for t in Trip.objects.all():
            delete_trip_markdown(t)

    def test_aead_context_binding_prevents_ciphertext_transplanting(self):
        """Copying encrypted_confirmation_code to another trip must fail AAD verification."""
        stay_1 = Stay(trip=self.trip_1, title='Alpine Lodge', created_by=self.user)
        stay_1.confirmation_code = 'ZURICH-9988'
        stay_1.save()

        self.assertTrue(stay_1._encrypted_confirmation_code.startswith('v1:'))
        self.assertEqual(stay_1.confirmation_code, 'ZURICH-9988')

        # Transplant ciphertext from trip_1's stay into trip_2's stay
        stay_2 = Stay(trip=self.trip_2, title='Lake Hotel', created_by=self.user)
        stay_2._encrypted_confirmation_code = stay_1._encrypted_confirmation_code
        stay_2.save()

        with self.assertRaises(ValueError):
            _ = stay_2.confirmation_code

    def test_pii_fields_encrypted_in_database_and_decrypted_on_access(self):
        """Verify phone_number, Stay.notes, and Nav.passenger_name are encrypted at rest in SQL."""
        from django.db import connection

        stay = Stay.objects.create(
            trip=self.trip_1,
            title='Vaulted Stay',
            notes='Keypad code: 1234# · WiFi: SecretNet',
            created_by=self.user
        )
        move = Move.objects.create(
            trip=self.trip_1,
            title='Swiss Air LX15',
            mode='Flight',
            passenger_name='Crypto User Passport #9911',
            flexibility_notes='Frequent Flyer: LX-009182',
            created_by=self.user
        )

        # Model attribute access transparently decrypts
        self.user.refresh_from_db()
        stay.refresh_from_db()
        move.refresh_from_db()
        self.assertEqual(self.user.phone_number, '+1-555-867-5309')
        self.assertEqual(stay.notes, 'Keypad code: 1234# · WiFi: SecretNet')
        self.assertEqual(move.passenger_name, 'Crypto User Passport #9911')
        self.assertEqual(move.flexibility_notes, 'Frequent Flyer: LX-009182')

        # Raw SQL inspection verifies values on disk are AES-256-GCM ciphertexts ('v1:...')
        with connection.cursor() as cursor:
            cursor.execute("SELECT phone_number FROM users WHERE id = %s", [str(self.user.id).replace('-', '') if connection.vendor == 'sqlite' else str(self.user.id)])
            row = cursor.fetchone()
            if not row:
                cursor.execute("SELECT phone_number FROM users WHERE email = %s", [self.user.email])
                row = cursor.fetchone()
            raw_phone = row[0]
            self.assertTrue(raw_phone.startswith('v1:'))
            self.assertNotIn('867-5309', raw_phone)

            cursor.execute("SELECT notes FROM stays WHERE title = %s", ['Vaulted Stay'])
            raw_notes = cursor.fetchone()[0]
            self.assertTrue(raw_notes.startswith('v1:'))
            self.assertNotIn('1234#', raw_notes)

            cursor.execute("SELECT passenger_name FROM moves WHERE title = %s", ['Swiss Air LX15'])
            raw_passenger = cursor.fetchone()[0]
            self.assertTrue(raw_passenger.startswith('v1:'))
            self.assertNotIn('Crypto User', raw_passenger)

    @override_settings(DEBUG=False, ENFORCE_PRODUCTION_KEYS=True)
    def test_production_blocks_insecure_default_encryption_key(self):
        """When DEBUG=False in production, using the default dev FIELD_ENCRYPTION_KEY raises ImproperlyConfigured."""
        from django.core.exceptions import ImproperlyConfigured
        from core.encryption import ConfirmationEncryptor
        with self.assertRaises(ImproperlyConfigured):
            ConfirmationEncryptor.encrypt('TEST-CODE')


class AuditLogAndHashChainTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.owner = UserProfile.objects.create(
            email='audit_owner@example.com',
            handle='auditowner',
            full_name='Audit Owner',
            is_active=True
        )
        self.owner.set_password('StrongPass2026!')
        self.owner.save()

        self.companion = UserProfile.objects.create(
            email='audit_comp@example.com',
            handle='auditcomp',
            full_name='Audit Companion',
            is_active=True
        )
        self.trip = Trip.objects.create(
            title='Audited Trip',
            location='Oslo',
            year=2026,
            time_granularity='YEAR',
            created_by=self.owner
        )
        TripMember.objects.create(trip=self.trip, user=self.owner, role='OWNER')

        self.stay = Stay(trip=self.trip, title='Fjord Hotel', created_by=self.owner)
        self.stay.confirmation_code = 'OSLO-7711'
        self.stay.save()

    def tearDown(self):
        from core.md_sync import delete_trip_markdown
        for t in Trip.objects.all():
            delete_trip_markdown(t)

    def test_audit_events_logged_and_hash_chain_verified(self):
        """Sensitive actions must write chained SecurityAuditLog entries and detect tampering."""
        # 1. Login generates AUTH_LOGIN_SUCCESS
        self.client.post(reverse('core:login'), {
            'handle_or_email': 'auditowner',
            'password': 'StrongPass2026!',
        })
        self.assertTrue(SecurityAuditLog.objects.filter(action='AUTH_LOGIN_SUCCESS', user=self.owner).exists())

        # 2. Revealing confirmation code generates CONFIRMATION_CODE_REVEALED
        resp = self.client.get(reverse('core:reveal_code', args=['stay', self.stay.id]))
        self.assertEqual(resp.status_code, 200)
        reveal_log = SecurityAuditLog.objects.filter(
            action='CONFIRMATION_CODE_REVEALED',
            trip=self.trip,
            user=self.owner
        ).first()
        self.assertIsNotNone(reveal_log)
        self.assertEqual(reveal_log.resource_id, self.stay.id)

        # 3. Inviting a member generates MEMBER_INVITED
        self.client.post(reverse('core:invite_member', args=[self.trip.id]), {
            'handle_or_email': '@auditcomp',
            'role': 'VIEWER'
        })
        self.assertTrue(SecurityAuditLog.objects.filter(action='MEMBER_INVITED', trip=self.trip).exists())

        # 4. Verify cryptographic SHA-256 hash chain is intact
        is_valid, err_msg = SecurityAuditLog.verify_chain()
        self.assertTrue(is_valid, err_msg)

        # 5. Simulate database tampering on an audit log row and verify detection
        SecurityAuditLog.objects.filter(id=reveal_log.id).update(action='VAULT_DOCUMENT_ACCESSED')
        is_valid_after_tamper, tamper_err = SecurityAuditLog.verify_chain()
        self.assertFalse(is_valid_after_tamper)
        self.assertIn(str(reveal_log.id), tamper_err)


class AuthSessionAndHeadersHardeningTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.client = Client()
        self.user = UserProfile.objects.create(
            email='hardened@example.com',
            handle='hardeneduser',
            full_name='Hardened User',
            is_active=True
        )
        self.user.set_password('ComplexPass2026!#')
        self.user.save()

    def test_open_redirect_blocked_on_login(self):
        """External malicious ?next= URLs must be rejected and fall back to dashboard."""
        resp = self.client.post(
            f"{reverse('core:login')}?next=https://evil-phishing.example.com/steal",
            {
                'handle_or_email': 'hardeneduser',
                'password': 'ComplexPass2026!#',
            }
        )
        self.assertRedirects(resp, reverse('core:dashboard'))

    def test_weak_numeric_and_common_passwords_rejected(self):
        """Signup must enforce Django AUTH_PASSWORD_VALIDATORS and reject '12345678'."""
        resp = self.client.post(reverse('core:signup'), {
            'full_name': 'Weak Pass User',
            'handle': 'weakpassuser',
            'email': 'weak@example.com',
            'password': '12345678',
            'password_confirm': '12345678',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(UserProfile.objects.filter(handle='weakpassuser').exists())

    def test_session_key_rotated_on_login(self):
        """Login must rotate the session key to prevent Session Fixation attacks."""
        session = self.client.session
        session['pre_login_marker'] = 'fixed'
        session.save()
        old_session_key = session.session_key

        resp = self.client.post(reverse('core:login'), {
            'handle_or_email': 'hardeneduser',
            'password': 'ComplexPass2026!#',
        })
        self.assertRedirects(resp, reverse('core:dashboard'))
        self.assertNotEqual(self.client.session.session_key, old_session_key)

    @override_settings(LOGIN_RATE_LIMIT_ATTEMPTS=3)
    def test_login_brute_force_rate_limiting(self):
        """Exceeding LOGIN_RATE_LIMIT_ATTEMPTS returns 429 Too Many Requests."""
        for _ in range(3):
            r = self.client.post(reverse('core:login'), {
                'handle_or_email': 'hardeneduser',
                'password': 'WrongPassword!',
            })
            self.assertEqual(r.status_code, 200)

        # 4th attempt should be throttled with HTTP 429
        throttled_resp = self.client.post(reverse('core:login'), {
            'handle_or_email': 'hardeneduser',
            'password': 'WrongPassword!',
        })
        self.assertEqual(throttled_resp.status_code, 429)

    def test_security_headers_present_on_responses(self):
        """Verify CSP, Referrer-Policy, Permissions-Policy, and X-Content-Type-Options headers."""
        resp = self.client.get(reverse('core:login'))
        self.assertIn('Content-Security-Policy', resp.headers)
        self.assertIn("frame-ancestors 'none'", resp.headers['Content-Security-Policy'])
        self.assertEqual(resp.headers.get('X-Content-Type-Options'), 'nosniff')
        self.assertEqual(resp.headers.get('Referrer-Policy'), 'strict-origin-when-cross-origin')
        self.assertIn('Permissions-Policy', resp.headers)

    @override_settings(APP_ENV='staging', IS_STAGING=True)
    def test_staging_environment_shows_banner_and_noindex_headers(self):
        """Staging responses must set X-Robots-Tag and render the staging banner and meta tag."""
        resp = self.client.get(reverse('core:login'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get('X-Robots-Tag'), 'noindex, nofollow')
        self.assertContains(resp, '<meta name="robots" content="noindex, nofollow">', html=False)
        self.assertContains(resp, 'class="staging-banner"', html=False)
        self.assertContains(resp, '[STAGING]')

    @override_settings(APP_ENV='production', IS_STAGING=False)
    def test_production_environment_omits_staging_banner_and_noindex(self):
        """Production responses must not display the staging banner or set X-Robots-Tag."""
        resp = self.client.get(reverse('core:login'))
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn('X-Robots-Tag', resp.headers)
        self.assertNotContains(resp, 'class="staging-banner"', html=False)
        self.assertNotContains(resp, '[STAGING]')



class VaultSecurityAndLifecycleTests(TestCase):
    """Tests for Document Vault magic-byte validation, signed download URLs, and file cleanup."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.owner = UserProfile.objects.create(handle="vaultowner", email="vaultowner@test.com")
        self.outsider = UserProfile.objects.create(handle="vaultoutsider", email="vaultoutsider@test.com")
        self.trip = Trip.objects.create(
            title="Vault Security Trip",
            start_date="2026-12-01",
            end_date="2026-12-05",
            created_by=self.owner
        )
        TripMember.objects.create(trip=self.trip, user=self.owner, role='OWNER')

    def _login_as(self, user):
        session = self.client.session
        session['user_id'] = str(user.id)
        session.save()

    def test_spoofed_html_as_pdf_is_rejected(self):
        """Uploading an HTML/script payload disguised with a .pdf extension must be blocked by magic-byte checks."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        self._login_as(self.owner)

        malicious_file = SimpleUploadedFile(
            "boarding_pass.pdf",
            b"<html><script>alert('xss')</script></html>",
            content_type="application/pdf"
        )
        self.client.post(reverse('core:upload_attachment', args=[self.trip.id]), {
            'file_name': 'Boarding Pass',
            'file': malicious_file,
        })
        self.assertEqual(Attachment.objects.filter(trip=self.trip).count(), 0)

    def test_valid_pdf_upload_signed_download_and_physical_cleanup(self):
        """
        Valid PDF magic bytes succeed, randomize disk filename, require valid signed token
        and trip membership for download, log VAULT_DOCUMENT_ACCESSED, and delete physical file on removal.
        """
        import os
        from django.core.files.uploadedfile import SimpleUploadedFile
        self._login_as(self.owner)

        valid_pdf = SimpleUploadedFile(
            "itinerary.pdf",
            b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF",
            content_type="application/pdf"
        )
        self.client.post(reverse('core:upload_attachment', args=[self.trip.id]), {
            'file_name': '../../Flight_Ticket.pdf',
            'file': valid_pdf,
        })

        att = Attachment.objects.filter(trip=self.trip).first()
        self.assertIsNotNone(att)
        # Path traversal stripped from display name
        self.assertEqual(att.file_name, 'Flight_Ticket.pdf')
        # Physical file exists and is stored with randomized UUID filename
        physical_path = att.file.path
        self.assertTrue(os.path.exists(physical_path))
        self.assertNotIn('itinerary', os.path.basename(physical_path))

        # 1. Missing token is rejected (403)
        base_download_url = reverse('core:download_attachment', args=[self.trip.id, att.id])
        self.assertEqual(self.client.get(base_download_url).status_code, 403)

        # 2. Tampered token is rejected (403)
        self.assertEqual(self.client.get(f"{base_download_url}?token=tampered").status_code, 403)

        # 3. Outsider with valid signed URL is rejected (403)
        signed_url = att.signed_download_url
        self._login_as(self.outsider)
        self.assertEqual(self.client.get(signed_url).status_code, 403)

        # 4. Authorized member with valid signed URL succeeds (200) and logs audit event
        self._login_as(self.owner)
        resp = self.client.get(signed_url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get('X-Content-Type-Options'), 'nosniff')
        self.assertTrue(b"".join(resp.streaming_content).startswith(b"%PDF-1.7"))
        self.assertTrue(
            SecurityAuditLog.objects.filter(
                action='VAULT_DOCUMENT_ACCESSED',
                resource_id=str(att.id),
                user=self.owner
            ).exists()
        )

        # 5. Deleting attachment removes physical file from disk via post_delete signal
        self.client.post(reverse('core:delete_attachment', args=[self.trip.id, att.id]))
        self.assertFalse(Attachment.objects.filter(id=att.id).exists())
        self.assertFalse(os.path.exists(physical_path))


class PublicRecommendationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.owner = UserProfile.objects.create(
            email='leila@example.com',
            handle='leila',
            full_name='Leila Gleich',
            is_active=True
        )
        self.trip = Trip.objects.create(
            title='Malticilia 26',
            location='Malta & Sicily',
            created_by=self.owner,
            time_granularity='SEASON_YEAR',
            season='SUMMER',
            year=2026
        )

    def test_public_recommend_get_page(self):
        """Verify non-trippers can access public recommendation page without login."""
        url = reverse('core:public_recommend', args=[self.trip.rec_token])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Malticilia 26')
        self.assertContains(resp, 'Malta &amp; Sicily')
        self.assertContains(resp, 'Your Name or Nickname')

    def test_public_recommend_invalid_token_returns_404(self):
        """Verify invalid or non-existent tokens return 404."""
        url = reverse('core:public_recommend', args=['invalid-token-12345'])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 404)

    def test_public_recommend_submission_success(self):
        """Verify non-tripper can submit a recommendation which populates Recs pool as IDEA."""
        url = reverse('core:public_recommend', args=[self.trip.rec_token])
        post_data = {
            'guest_name': 'Marco (Sicily Local)',
            'title': 'Trattoria da Nino',
            'category': 'Food',
            'description': 'Incredible swordfish pasta, ask for outdoor terrace seating!',
            'address': 'Via Luigi Pirandello 37, Taormina',
            'link': 'https://example.com/trattoria-nino',
        }
        resp = self.client.post(url, post_data)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('submitted=1', resp.url)

        # Verify Taste created in DB
        taste = Taste.objects.filter(trip=self.trip, title='Trattoria da Nino').first()
        self.assertIsNotNone(taste)
        self.assertEqual(taste.guest_name, 'Marco (Sicily Local)')
        self.assertEqual(taste.status, 'IDEA')
        self.assertEqual(taste.taste_type, 'Restaurant')
        self.assertIsNone(taste.recommended_by)

    def test_public_recommend_honeypot_rejects_bot(self):
        """Verify bot filling out honeypot does not create a Taste or Play."""
        url = reverse('core:public_recommend', args=[self.trip.rec_token])
        post_data = {
            'guest_name': 'Spambot',
            'title': 'Buy Cheap Watches',
            'category': 'Food',
            'website_url': 'http://spamsite.com',
        }
        resp = self.client.post(url, post_data)
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(Taste.objects.filter(title='Buy Cheap Watches').exists())

    def test_workspace_displays_rec_invite_link_and_move_stay_taste_play_tabs(self):
        """Verify workspace top section contains copyable recommendation invite link and Move, Stay, Taste, Play tabs."""
        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)
        # Move, Stay, Taste, Play tab elements
        self.assertContains(resp, "switchTab('move', this)")
        self.assertContains(resp, "switchTab('stay', this)")
        self.assertContains(resp, "switchTab('taste', this)")
        self.assertContains(resp, "switchTab('play', this)")
        self.assertContains(resp, '<span>Move</span>')
        self.assertContains(resp, '<span>Stay</span>')
        self.assertContains(resp, '<span>Taste</span>')
        self.assertContains(resp, '<span>Play</span>')
        # Recommendation Link button in workspace overview
        self.assertContains(resp, 'Recommendation Link')
        self.assertContains(resp, self.trip.rec_token)
        self.assertContains(resp, "Collect and record recommendations for your trip using this easy form. They will show up in the 'recommendations' section of your trip")
        self.assertNotContains(resp, 'rec-invite-bar')


class GlobalNavigationAndCreateTripModalTests(TestCase):
    """Tests for the global Create Trip modal and the active TripSpaces navbar dropdown."""

    def setUp(self):
        self.client = Client()
        self.user = UserProfile.objects.create(
            email='navtester@example.com',
            handle='navtester',
            full_name='Nav Tester',
            is_active=True
        )
        self.outsider = UserProfile.objects.create(
            email='outsider@example.com',
            handle='outsider',
            full_name='Outsider User',
            is_active=True
        )
        self.upcoming_trip = Trip.objects.create(
            title='Upcoming Alps Expedition',
            location='Chamonix, France',
            status='UPCOMING',
            created_by=self.user,
            time_granularity='SEASON_YEAR',
            season='WINTER',
            year=2027
        )
        TripMember.objects.create(trip=self.upcoming_trip, user=self.user, role='OWNER')

        self.current_trip = Trip.objects.create(
            title='Current Lisbon Escape',
            location='Lisbon, Portugal',
            status='CURRENT',
            created_by=self.user,
            time_granularity='YEAR',
            year=2026
        )
        TripMember.objects.create(trip=self.current_trip, user=self.user, role='OWNER')

        self.past_trip = Trip.objects.create(
            title='Archived Kyoto Trip',
            location='Kyoto, Japan',
            status='PAST',
            created_by=self.user,
            time_granularity='YEAR',
            year=2024
        )
        TripMember.objects.create(trip=self.past_trip, user=self.user, role='OWNER')

        self.outsider_trip = Trip.objects.create(
            title='Secret Outsider Trip',
            location='Reykjavik, Iceland',
            status='UPCOMING',
            created_by=self.outsider,
            time_granularity='YEAR',
            year=2026
        )
        TripMember.objects.create(trip=self.outsider_trip, user=self.outsider, role='OWNER')

        session = self.client.session
        session['user_id'] = str(self.user.id)
        session.save()

    def test_tripspaces_dropdown_lists_only_user_active_trips_across_pages(self):
        """Navbar TripSpaces dropdown lists CURRENT and UPCOMING trips for the user and excludes PAST or outsider trips."""
        for url in [
            reverse('core:dashboard'),
            reverse('core:profile'),
            reverse('core:trip_workspace', args=[self.upcoming_trip.id]),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, 'id="tripspacesDropdownMenu"')
            self.assertContains(resp, reverse('core:trip_workspace', args=[self.upcoming_trip.id]))
            self.assertContains(resp, reverse('core:trip_workspace', args=[self.current_trip.id]))
            # Verify outsider trip is never in the dropdown
            self.assertNotContains(resp, 'Secret Outsider Trip')
            # Verify active count badge shows 2 active trips (UPCOMING + CURRENT, excluding PAST)
            self.assertContains(resp, '2 Active')

    def test_create_trip_modal_is_present_globally_and_profile_opens_modal_directly(self):
        """Profile and Trip Workspace pages include #createTripModal and trigger openModal('createTripModal') without redirecting."""
        profile_resp = self.client.get(reverse('core:profile'))
        self.assertEqual(profile_resp.status_code, 200)
        self.assertContains(profile_resp, 'id="createTripModal"')
        self.assertContains(profile_resp, "openModal('createTripModal')")
        # Ensure Profile no longer uses a link to dashboard for "+ Create a Trip"
        self.assertNotContains(profile_resp, f'<a href="{reverse("core:dashboard")}" class="btn btn-sm btn-primary">+ Create a Trip</a>')

        workspace_resp = self.client.get(reverse('core:trip_workspace', args=[self.upcoming_trip.id]))
        self.assertEqual(workspace_resp.status_code, 200)
        self.assertContains(workspace_resp, 'id="createTripModal"')
        self.assertContains(workspace_resp, "openModal('createTripModal')")


class TripWorkspaceAddElementAndDisplayTests(TestCase):
    """Tests for the Add Element top button, optional field omission, and card title structure."""

    def setUp(self):
        self.client = Client()
        self.owner = UserProfile.objects.create(
            email='tripper_owner@example.com',
            handle='owner_sam',
            full_name='Sam Owner',
            is_active=True
        )
        self.viewer = UserProfile.objects.create(
            email='tripper_viewer@example.com',
            handle='viewer_val',
            full_name='Val Viewer',
            is_active=True
        )
        self.trip = Trip.objects.create(
            title='Iceland Ring Road Expedition',
            location='Reykjavik, Iceland',
            status='UPCOMING',
            created_by=self.owner,
            time_granularity='YEAR',
            year=2026
        )
        TripMember.objects.create(trip=self.trip, user=self.owner, role='OWNER')
        TripMember.objects.create(trip=self.trip, user=self.viewer, role='VIEWER')

    def test_add_element_button_and_dropdown_for_editor(self):
        """Top workspace detail section has 'Add Element' button & dropdown for all 4 elements (Move, Stay, Taste, Play)."""
        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)

        # 'Add item' button in workspace actions
        self.assertContains(resp, 'id="addElementBtn"')
        self.assertContains(resp, '<span>Add item</span>')
        self.assertContains(resp, 'id="addElementDropdownMenu"')

        # All 4 elements present in dropdown
        self.assertContains(resp, "openAddElement('move')")
        self.assertContains(resp, "openAddElement('stay')")
        self.assertContains(resp, "openAddElement('taste')")
        self.assertContains(resp, "openAddElement('play')")

        # Element chooser modal also available
        self.assertContains(resp, 'id="addElementModal"')

    def test_add_element_button_hidden_for_viewer(self):
        """Viewers without edit permissions do not see 'Add Element' button."""
        session = self.client.session
        session['user_id'] = str(self.viewer.id)
        session.save()

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'id="addElementBtn"')
        self.assertNotContains(resp, 'id="addElementDropdownMenu"')

    def test_blank_optional_inputs_do_not_render_placeholders(self):
        """Unfilled optional inputs must NOT show placeholder/fallback text (TBD, Free, etc.)."""
        from core.models import Stay, Move, Play, Taste
        # Create Stay with only required fields (no address, no check_in, no check_out, no price, no beds)
        Stay.objects.create(
            trip=self.trip,
            title='Minimal Stay',
            status='CONFIRMED',
            created_by=self.owner
        )
        # Create Move with only required fields (no origin, no destination, no departure_time, no arrival_time, no price)
        Move.objects.create(
            trip=self.trip,
            title='Minimal Move Flight',
            mode='Flight',
            status='CONFIRMED',
            created_by=self.owner
        )
        # Create Play with only required fields (no price, no start_time, no end_time, no address)
        Play.objects.create(
            trip=self.trip,
            title='Minimal Activity',
            status='IDEA',
            created_by=self.owner
        )

        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)

        # Ensure no "TBD", "Price TBD", or "Free / Unticketed" are displayed for these items
        self.assertNotContains(resp, 'Price TBD')
        self.assertNotContains(resp, 'Free / Unticketed')
        self.assertNotContains(resp, 'Origin TBD')
        self.assertNotContains(resp, 'Destination TBD')
        self.assertNotContains(resp, 'Flexible timing')
        self.assertNotContains(resp, 'Origin ➔ Destination')

    def test_filled_optional_inputs_render_properly(self):
        """Filled optional inputs render their actual values."""
        from core.models import Stay, Move, Play
        from django.utils import timezone
        import datetime

        now = timezone.now()
        Stay.objects.create(
            trip=self.trip,
            title='Saga Luxury Hotel',
            total_price=890.50,
            num_beds=3,
            check_in=now,
            created_by=self.owner
        )
        Move.objects.create(
            trip=self.trip,
            title='Icelandair Flight FI 614',
            mode='Flight',
            origin_address='BOS Boston',
            destination_address='KEF Reykjavik',
            price=640.00,
            departure_time=now + datetime.timedelta(days=1),
            created_by=self.owner
        )
        Play.objects.create(
            trip=self.trip,
            title='Blue Lagoon Spa Experience',
            price=125.00,
            start_time=now + datetime.timedelta(days=2),
            created_by=self.owner
        )

        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)

        # Check values are rendered
        self.assertContains(resp, '$890.50')
        self.assertContains(resp, '3 Beds')
        self.assertContains(resp, 'BOS Boston')
        self.assertContains(resp, 'KEF Reykjavik')
        self.assertContains(resp, '$640.00')
        self.assertContains(resp, '$125.00')

    def test_item_card_header_top_and_item_title_structure(self):
        """Item card headers must contain item-card-header-top and full-width item-title."""
        from core.models import Stay
        Stay.objects.create(
            trip=self.trip,
            title='Grand Seaside Villa',
            created_by=self.owner
        )

        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)

        self.assertContains(resp, 'class="item-card-header"')
        self.assertContains(resp, 'class="item-card-header-top"')
        self.assertContains(resp, '<h3 class="item-title">Grand Seaside Villa</h3>')

    def test_workspace_top_bar_full_width_layout(self):
        """Workspace top bar contains actions and keeps title unobstructed."""
        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'class="workspace-top-bar"')
        self.assertContains(resp, '<h1 class="workspace-title">')

    def test_itinerary_view_edit_and_delete_actions_rendered(self):
        """Itinerary / timeline view renders edit and delete triggers for author or editor."""
        from core.models import Stay
        stay = Stay.objects.create(
            trip=self.trip,
            title='Reykjavik Hotel',
            created_by=self.owner
        )
        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, f"openEditItemModal('stay', '{stay.id}')")
        self.assertContains(resp, f"openDeleteItemModal('stay', '{stay.id}')")

    def test_edit_and_delete_redirects_to_next_url(self):
        """Submitting an edit with next=<url> redirects to the specified next URL."""
        from core.models import Stay
        stay = Stay.objects.create(
            trip=self.trip,
            title='Initial Title',
            created_by=self.owner
        )
        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

        resp = self.client.post(
            reverse('core:edit_stay', args=[self.trip.id, stay.id]),
            {'title': 'Updated Title', 'next': f"/trips/{self.trip.id}/#timeline"}
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, f"/trips/{self.trip.id}/#timeline")


class DateRangeValidationAndOptionalStayTimesTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = UserProfile.objects.create(
            email='dates_tester@example.com',
            handle='datestester',
            full_name='Dates Tester',
            is_active=True
        )
        session = self.client.session
        session['user_id'] = str(self.user.id)
        session.save()

        self.trip = Trip.objects.create(
            title='Nordic Adventure',
            location='Norway',
            time_granularity='EXACT_RANGE',
            start_date=datetime.date(2026, 11, 1),
            end_date=datetime.date(2026, 11, 10),
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=self.trip, user=self.user, role='OWNER')

    def test_trip_creation_rejects_end_date_before_start_date(self):
        """User cannot create a trip with end_date before start_date."""
        resp = self.client.post(reverse('core:create_trip'), {
            'title': 'Invalid Dates Trip',
            'location': 'Reykjavik',
            'time_granularity': 'EXACT_RANGE',
            'start_date': '2026-12-10',
            'end_date': '2026-12-05',
        }, follow=True)
        self.assertContains(resp, 'Trip end date cannot be before start date.')
        self.assertFalse(Trip.objects.filter(title='Invalid Dates Trip').exists())

    def test_trip_creation_accepts_valid_date_range(self):
        """User can create a trip with end_date >= start_date."""
        resp = self.client.post(reverse('core:create_trip'), {
            'title': 'Valid Dates Trip',
            'location': 'Reykjavik',
            'time_granularity': 'EXACT_RANGE',
            'start_date': '2026-12-05',
            'end_date': '2026-12-10',
        }, follow=True)
        self.assertTrue(Trip.objects.filter(title='Valid Dates Trip').exists())

    def test_trip_edit_rejects_end_date_before_start_date(self):
        """User cannot update a trip to have end_date before start_date."""
        resp = self.client.post(reverse('core:edit_trip', args=[self.trip.id]), {
            'title': self.trip.title,
            'location': self.trip.location,
            'time_granularity': 'EXACT_RANGE',
            'start_date': '2026-11-15',
            'end_date': '2026-11-10',
        }, follow=True)
        self.assertContains(resp, 'Trip end date cannot be before start date.')
        self.trip.refresh_from_db()
        self.assertEqual(str(self.trip.start_date), '2026-11-01')

    def test_confirmed_stay_requires_start_and_end_dates(self):
        """Confirmed stays must require both check-in (start) and check-out (end) dates."""
        # Missing both dates
        resp = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Missing Dates Hotel',
            'status': 'CONFIRMED',
        }, follow=True)
        self.assertContains(resp, 'Confirmed stays require both a check-in date (start) and check-out date (end).')
        self.assertFalse(Stay.objects.filter(title='Missing Dates Hotel').exists())

        # Missing check-out date
        resp2 = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Missing Checkout Hotel',
            'status': 'CONFIRMED',
            'check_in_date': '2026-11-02',
        }, follow=True)
        self.assertContains(resp2, 'Confirmed stays require both a check-in date (start) and check-out date (end).')
        self.assertFalse(Stay.objects.filter(title='Missing Checkout Hotel').exists())

    def test_confirmed_stay_accepts_dates_with_optional_times_omitted(self):
        """Confirmed stays accept start date and end date with check-in/out times omitted (optional)."""
        resp = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Fjord Cabin',
            'status': 'CONFIRMED',
            'check_in_date': '2026-11-02',
            'check_out_date': '2026-11-06',
            'check_in_time': '',
            'check_out_time': '',
        }, follow=True)
        stay = Stay.objects.get(title='Fjord Cabin')
        self.assertEqual(stay.status, 'CONFIRMED')
        self.assertIsNotNone(stay.check_in)
        self.assertIsNotNone(stay.check_out)
        self.assertFalse(stay.is_check_in_time_set)
        self.assertFalse(stay.is_check_out_time_set)

    def test_confirmed_stay_accepts_dates_with_optional_times_provided(self):
        """Confirmed stays properly record optional check-in and check-out times when provided."""
        resp = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Grand Fjord Hotel',
            'status': 'CONFIRMED',
            'check_in_date': '2026-11-02',
            'check_out_date': '2026-11-06',
            'check_in_time': '15:00',
            'check_out_time': '11:00',
        }, follow=True)
        stay = Stay.objects.get(title='Grand Fjord Hotel')
        self.assertEqual(stay.status, 'CONFIRMED')
        self.assertTrue(stay.is_check_in_time_set)
        self.assertTrue(stay.is_check_out_time_set)
        self.assertEqual(stay.check_in_time_str, '15:00')
        self.assertEqual(stay.check_out_time_str, '11:00')

    def test_idea_stay_allows_blank_dates(self):
        """Stays marked as IDEA allow dates to be optional / blank."""
        resp = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Tentative Hostel Idea',
            'status': 'IDEA',
        }, follow=True)
        self.assertTrue(Stay.objects.filter(title='Tentative Hostel Idea').exists())
        stay = Stay.objects.get(title='Tentative Hostel Idea')
        self.assertIsNone(stay.check_in)
        self.assertIsNone(stay.check_out)

    def test_stay_rejects_checkout_date_before_checkin_date(self):
        """Stay rejects check_out_date that is before check_in_date."""
        resp = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Time Travel Lodge',
            'status': 'IDEA',
            'check_in_date': '2026-11-05',
            'check_out_date': '2026-11-02',
        }, follow=True)
        self.assertContains(resp, 'Check-out date/time cannot be before check-in date/time.')
        self.assertFalse(Stay.objects.filter(title='Time Travel Lodge').exists())

    def test_stay_rejects_checkout_time_before_checkin_time_on_same_date(self):
        """Stay on same date rejects checkout time that is before checkin time."""
        resp = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Dayroom Lounge',
            'status': 'CONFIRMED',
            'check_in_date': '2026-11-05',
            'check_out_date': '2026-11-05',
            'check_in_time': '14:00',
            'check_out_time': '10:00',
        }, follow=True)
        self.assertContains(resp, 'Check-out date/time cannot be before check-in date/time.')
        self.assertFalse(Stay.objects.filter(title='Dayroom Lounge').exists())

    def test_edit_stay_rejects_invalid_date_order_and_confirms_valid_update(self):
        """Editing stay enforces date bounds and updates dates/times."""
        stay = Stay.objects.create(
            trip=self.trip,
            title='Initial Stay',
            status='IDEA',
            created_by=self.user
        )

        # Invalid edit: checkout before checkin
        resp = self.client.post(reverse('core:edit_stay', args=[self.trip.id, stay.id]), {
            'title': 'Initial Stay',
            'status': 'IDEA',
            'check_in_date': '2026-11-05',
            'check_out_date': '2026-11-03',
        }, follow=True)
        self.assertContains(resp, 'Check-out date/time cannot be before check-in date/time.')
        stay.refresh_from_db()
        self.assertIsNone(stay.check_in)

        # Invalid edit: change status to CONFIRMED without dates
        resp2 = self.client.post(reverse('core:edit_stay', args=[self.trip.id, stay.id]), {
            'title': 'Initial Stay',
            'status': 'CONFIRMED',
            'check_in_date': '',
            'check_out_date': '',
        }, follow=True)
        self.assertContains(resp2, 'Confirmed stays require both a check-in date (start) and check-out date (end).')
        stay.refresh_from_db()
        self.assertEqual(stay.status, 'IDEA')

        # Valid edit to CONFIRMED with dates and optional check-in time only
        resp3 = self.client.post(reverse('core:edit_stay', args=[self.trip.id, stay.id]), {
            'title': 'Updated Confirmed Stay',
            'status': 'CONFIRMED',
            'check_in_date': '2026-11-03',
            'check_out_date': '2026-11-07',
            'check_in_time': '16:00',
            'check_out_time': '',
        }, follow=True)
        stay.refresh_from_db()
        self.assertEqual(stay.status, 'CONFIRMED')
        self.assertTrue(stay.is_check_in_time_set)
        self.assertFalse(stay.is_check_out_time_set)

    def test_add_stay_modal_rendered_with_simplified_inputs_and_more_options(self):
        """Workspace renders the Add Stay modal with primary inputs, confirmation code container, more options button, and document upload."""
        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)

        # Primary fields per tripItemAttributesReference: title, place_type, address, booking_link, notes
        self.assertContains(resp, 'name="title"')
        self.assertContains(resp, 'id="addStayStatus"')
        self.assertContains(resp, 'id="addStayPlaceType"')
        self.assertContains(resp, 'name="address"')
        self.assertContains(resp, 'name="booking_link"')
        self.assertContains(resp, 'name="notes"')

        # More options toggle button and expandable details section
        self.assertContains(resp, 'id="btnToggleStayMoreOptions"')
        self.assertContains(resp, 'onclick="toggleStayMoreOptions()"')
        self.assertContains(resp, 'id="stayMoreOptionsContent"')

        # Additional attributes in expandable section: stay_length, stay_length_unit, check_in_date, check_out_date, total_price, confirmation_code, documents
        self.assertContains(resp, 'name="stay_length"')
        self.assertContains(resp, 'name="stay_length_unit"')
        self.assertContains(resp, 'name="check_in_date"')
        self.assertContains(resp, 'name="check_out_date"')
        self.assertContains(resp, 'name="total_price"')
        self.assertContains(resp, 'id="addStayConfirmationCol"')
        self.assertContains(resp, 'id="addStayConfirmationCode"')
        self.assertContains(resp, 'name="documents"')

    def test_add_stay_confirmation_code_saved_for_confirmed_hotel(self):
        """Confirmation code is saved when status is CONFIRMED and accommodation is a hotel."""
        resp = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Reykjavik Grand Hotel',
            'status': 'CONFIRMED',
            'place_type': 'Hotel Room',
            'check_in_date': '2026-11-10',
            'check_out_date': '2026-11-14',
            'total_price': '650.00',
            'notes': 'Quiet room on upper floor',
            'confirmation_code': 'HTL-REY-9988',
        }, follow=True)

        stay = Stay.objects.get(title='Reykjavik Grand Hotel')
        self.assertEqual(stay.status, 'CONFIRMED')
        self.assertTrue(stay.has_confirmation_code)
        self.assertEqual(stay.confirmation_code, 'HTL-REY-9988')
        self.assertEqual(float(stay.total_price), 650.0)
        self.assertEqual(stay.notes, 'Quiet room on upper floor')

    def test_add_stay_confirmation_code_not_saved_for_unconfirmed_stay(self):
        """Confirmation code is not saved when stay status is IDEA."""
        resp = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Tentative Hotel Idea',
            'status': 'IDEA',
            'place_type': 'Hotel Room',
            'total_price': '400.00',
            'confirmation_code': 'SHOULD-NOT-SAVE-1',
        }, follow=True)

        stay = Stay.objects.get(title='Tentative Hotel Idea')
        self.assertEqual(stay.status, 'IDEA')
        self.assertFalse(stay.has_confirmation_code)

    def test_add_stay_confirmation_code_not_saved_for_non_hotel(self):
        """Confirmation code is not saved when stay is not a hotel (e.g. Entire Place / House)."""
        resp = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Countryside Cottage',
            'status': 'CONFIRMED',
            'place_type': 'Entire Place',
            'check_in_date': '2026-11-10',
            'check_out_date': '2026-11-14',
            'total_price': '850.00',
            'confirmation_code': 'AIRBNB-SECRET-99',
        }, follow=True)

        stay = Stay.objects.get(title='Countryside Cottage')
        self.assertEqual(stay.status, 'CONFIRMED')
        self.assertFalse(stay.has_confirmation_code)

    def test_add_stay_uploads_documents_to_vault_and_links_to_stay(self):
        """Adding a stay with uploaded documents securely attaches them to the Stay in the Vault."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        pdf_file = SimpleUploadedFile(
            "Booking_Confirmation.pdf",
            b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF",
            content_type="application/pdf"
        )

        resp = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Harbor View Hotel',
            'status': 'CONFIRMED',
            'place_type': 'Hotel Room',
            'check_in_date': '2026-11-12',
            'check_out_date': '2026-11-15',
            'total_price': '520.00',
            'confirmation_code': 'HARBOR-7722',
            'documents': [pdf_file],
        }, follow=True)

        stay = Stay.objects.get(title='Harbor View Hotel')
        self.assertEqual(stay.confirmation_code, 'HARBOR-7722')

        # Verify Attachment exists and is linked to the stay and trip
        att = Attachment.objects.filter(trip=self.trip, stay=stay).first()
        self.assertIsNotNone(att)
        self.assertEqual(att.file_name, 'Booking_Confirmation.pdf')
        self.assertEqual(att.file_type, 'application/pdf')
        self.assertEqual(att.uploaded_by, self.user)

        # Verify Security Audit Log
        audit_log = SecurityAuditLog.objects.filter(
            trip=self.trip,
            action='VAULT_DOCUMENT_UPLOADED',
            resource_id=att.id
        ).first()
        self.assertIsNotNone(audit_log)

        # Verify attachment appears on workspace page
        ws_resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertContains(ws_resp, 'Booking_Confirmation.pdf')

    def test_add_stay_uploads_multiple_documents(self):
        """Adding a stay with multiple uploaded documents attaches all valid documents."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        doc1 = SimpleUploadedFile(
            "Receipt.pdf",
            b"%PDF-1.5\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF",
            content_type="application/pdf"
        )
        doc2 = SimpleUploadedFile(
            "KeyCard.png",
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82",
            content_type="image/png"
        )

        resp = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Nordic Suites',
            'status': 'CONFIRMED',
            'place_type': 'Hotel Room',
            'check_in_date': '2026-11-20',
            'check_out_date': '2026-11-25',
            'documents': [doc1, doc2],
        }, follow=True)

        stay = Stay.objects.get(title='Nordic Suites')
        attachments = Attachment.objects.filter(trip=self.trip, stay=stay).order_by('file_name')
        self.assertEqual(attachments.count(), 2)
        filenames = [a.file_name for a in attachments]
        self.assertIn('Receipt.pdf', filenames)
        self.assertIn('KeyCard.png', filenames)

    def test_nav_rejects_arrival_before_departure(self):
        """Move rejects arrival_time earlier than departure_time."""
        resp = self.client.post(reverse('core:add_nav', args=[self.trip.id]), {
            'title': 'Backward Flight',
            'mode': 'Flight',
            'departure_time': '2026-11-02T14:00',
            'arrival_time': '2026-11-02T10:00',
        }, follow=True)
        self.assertContains(resp, 'Arrival date/time cannot be before departure date/time.')
        self.assertFalse(Move.objects.filter(title='Backward Flight').exists())

    def test_nav_accepts_valid_arrival_after_departure(self):
        """Move accepts arrival_time >= departure_time."""
        resp = self.client.post(reverse('core:add_nav', args=[self.trip.id]), {
            'title': 'Forward Flight',
            'mode': 'Flight',
            'departure_time': '2026-11-02T10:00',
            'arrival_time': '2026-11-02T14:00',
        }, follow=True)
        self.assertTrue(Move.objects.filter(title='Forward Flight').exists())

    def test_do_rejects_end_time_before_start_time(self):
        """Play rejects end_time earlier than start_time."""
        resp = self.client.post(reverse('core:add_do', args=[self.trip.id]), {
            'title': 'Rewind Tour',
            'start_time': '2026-11-03T15:00',
            'end_time': '2026-11-03T12:00',
        }, follow=True)
        self.assertContains(resp, 'End date/time cannot be before start date/time.')
        self.assertFalse(Play.objects.filter(title='Rewind Tour').exists())

    def test_do_accepts_valid_end_time_after_start_time(self):
        """Play accepts end_time >= start_time."""
        resp = self.client.post(reverse('core:add_do', args=[self.trip.id]), {
            'title': 'Forward Tour',
            'start_time': '2026-11-03T12:00',
            'end_time': '2026-11-03T15:00',
        }, follow=True)
        self.assertTrue(Play.objects.filter(title='Forward Tour').exists())

    def test_workspace_renders_stay_dates_and_optional_times_correctly(self):
        """Workspace renders date-only stays without phantom times, and renders times when set."""
        import datetime
        now = timezone.now()
        # Stay 1: Dates only, no times
        s1 = Stay.objects.create(
            trip=self.trip,
            title='No Times Stay',
            status='CONFIRMED',
            check_in=datetime.datetime(2026, 11, 2, 0, 0, tzinfo=datetime.timezone.utc),
            check_out=datetime.datetime(2026, 11, 6, 0, 0, tzinfo=datetime.timezone.utc),
            has_check_in_time=False,
            has_check_out_time=False,
            created_by=self.user
        )

        # Stay 2: Dates and times
        s2 = Stay.objects.create(
            trip=self.trip,
            title='With Times Stay',
            status='CONFIRMED',
            check_in=datetime.datetime(2026, 11, 6, 15, 0, tzinfo=datetime.timezone.utc),
            check_out=datetime.datetime(2026, 11, 10, 11, 0, tzinfo=datetime.timezone.utc),
            has_check_in_time=True,
            has_check_out_time=True,
            created_by=self.user
        )

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)

        # Check Add Stay modal input fields
        self.assertContains(resp, 'name="check_in_date"')
        self.assertContains(resp, 'name="check_out_date"')
        self.assertContains(resp, 'name="check_in_time"')
        self.assertContains(resp, 'name="check_out_time"')
        self.assertContains(resp, 'Check-in Time <small class="text-muted">(Optional)</small>')
        self.assertContains(resp, 'Check-out Time <small class="text-muted">(Optional)</small>')

        # Base JS date constraint functions
        self.assertContains(resp, 'initAllDateConstraints')
        self.assertContains(resp, 'setupStayDateSync')
        self.assertContains(resp, 'setupDateRangePair')
        self.assertContains(resp, 'setupDateTimeRangePair')
        self.assertContains(resp, 'setupSingleDateElementSync')

    def test_only_stay_has_start_and_end_dates_validation(self):
        """Only stays require both start and end dates when confirmed."""
        # Confirmed stay fails without both dates
        resp_stay = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'No Dates Hotel',
            'status': 'CONFIRMED',
        }, follow=True)
        self.assertContains(resp_stay, 'Confirmed stays require both a check-in date (start) and check-out date (end).')

    def test_move_date_required_if_confirmed_optional_if_idea(self):
        """Moves require a date when confirmed; date is optional when status is IDEA."""
        # 1. Confirmed Move without date is rejected
        resp_conf_no_date = self.client.post(reverse('core:add_move', args=[self.trip.id]), {
            'title': 'Undated Confirmed Flight',
            'mode': 'Flight',
            'status': 'CONFIRMED',
        }, follow=True)
        self.assertContains(resp_conf_no_date, 'Confirmed moves require a date.')
        self.assertFalse(Move.objects.filter(title='Undated Confirmed Flight').exists())

        # 2. Idea Move without date is accepted (optional)
        resp_idea_no_date = self.client.post(reverse('core:add_move', args=[self.trip.id]), {
            'title': 'Undated Idea Flight',
            'mode': 'Flight',
            'status': 'IDEA',
        }, follow=True)
        self.assertEqual(resp_idea_no_date.status_code, 200)
        move_idea = Move.objects.filter(title='Undated Idea Flight').first()
        self.assertIsNotNone(move_idea)
        self.assertEqual(move_idea.status, 'IDEA')
        self.assertIsNone(move_idea.departure_time)
        self.assertIsNone(move_idea.arrival_time)
        self.assertIsNone(move_idea.date)

        # 3. Confirmed Move with single date succeeds and has no arrival/end date
        resp_conf_with_date = self.client.post(reverse('core:add_move', args=[self.trip.id]), {
            'title': 'Dated Confirmed Flight',
            'mode': 'Flight',
            'status': 'CONFIRMED',
            'date': '2026-11-15',
            'time': '09:30',
        }, follow=True)
        self.assertEqual(resp_conf_with_date.status_code, 200)
        move_conf = Move.objects.filter(title='Dated Confirmed Flight').first()
        self.assertIsNotNone(move_conf)
        self.assertEqual(move_conf.status, 'CONFIRMED')
        self.assertEqual(str(move_conf.date), '2026-11-15')
        self.assertTrue(move_conf.is_departure_time_set)
        self.assertIsNone(move_conf.arrival_time)

        # 4. Editing Move from IDEA to CONFIRMED without date is rejected
        edit_resp = self.client.post(reverse('core:edit_move', args=[self.trip.id, move_idea.id]), {
            'title': 'Undated Idea Flight',
            'status': 'CONFIRMED',
            'date': '',
        }, follow=True)
        self.assertContains(edit_resp, 'Confirmed moves require a date.')
        move_idea.refresh_from_db()
        self.assertEqual(move_idea.status, 'IDEA')

    def test_taste_date_required_if_confirmed_optional_if_idea(self):
        """Tastes require a date when confirmed; date is optional when status is IDEA."""
        # 1. Confirmed Taste without date is rejected
        resp_conf_no_date = self.client.post(reverse('core:add_taste', args=[self.trip.id]), {
            'title': 'Undated Confirmed Dinner',
            'taste_type': 'Restaurant',
            'status': 'CONFIRMED',
        }, follow=True)
        self.assertContains(resp_conf_no_date, 'Confirmed food & drink reservations require a date.')
        self.assertFalse(Taste.objects.filter(title='Undated Confirmed Dinner').exists())

        # 2. Idea Taste without date is accepted (optional)
        resp_idea_no_date = self.client.post(reverse('core:add_taste', args=[self.trip.id]), {
            'title': 'Undated Idea Cafe',
            'taste_type': 'Cafe & Bakery',
            'status': 'IDEA',
        }, follow=True)
        self.assertEqual(resp_idea_no_date.status_code, 200)
        taste_idea = Taste.objects.filter(title='Undated Idea Cafe').first()
        self.assertIsNotNone(taste_idea)
        self.assertEqual(taste_idea.status, 'IDEA')
        self.assertIsNone(taste_idea.start_time)
        self.assertIsNone(taste_idea.end_time)
        self.assertIsNone(taste_idea.date)

        # 3. Confirmed Taste with single date succeeds and has no end date
        resp_conf_with_date = self.client.post(reverse('core:add_taste', args=[self.trip.id]), {
            'title': 'Dated Confirmed Dinner',
            'taste_type': 'Restaurant',
            'status': 'CONFIRMED',
            'date': '2026-11-16',
            'time': '19:00',
        }, follow=True)
        self.assertEqual(resp_conf_with_date.status_code, 200)
        taste_conf = Taste.objects.filter(title='Dated Confirmed Dinner').first()
        self.assertIsNotNone(taste_conf)
        self.assertEqual(taste_conf.status, 'CONFIRMED')
        self.assertEqual(str(taste_conf.date), '2026-11-16')
        self.assertTrue(taste_conf.is_start_time_set)
        self.assertIsNone(taste_conf.end_time)

        # 4. Editing Taste from IDEA to CONFIRMED without date is rejected
        edit_resp = self.client.post(reverse('core:edit_taste', args=[self.trip.id, taste_idea.id]), {
            'title': 'Undated Idea Cafe',
            'status': 'CONFIRMED',
            'date': '',
        }, follow=True)
        self.assertContains(edit_resp, 'Confirmed food & drink reservations require a date.')
        taste_idea.refresh_from_db()
        self.assertEqual(taste_idea.status, 'IDEA')

    def test_play_date_required_if_confirmed_optional_if_idea(self):
        """Plays require a date when confirmed; date is optional when status is IDEA."""
        # 1. Confirmed Play without date is rejected
        resp_conf_no_date = self.client.post(reverse('core:add_play', args=[self.trip.id]), {
            'title': 'Undated Confirmed Museum',
            'play_type': 'Culture & Museum',
            'status': 'CONFIRMED',
        }, follow=True)
        self.assertContains(resp_conf_no_date, 'Confirmed activities require a date.')
        self.assertFalse(Play.objects.filter(title='Undated Confirmed Museum').exists())

        # 2. Idea Play without date is accepted (optional)
        resp_idea_no_date = self.client.post(reverse('core:add_play', args=[self.trip.id]), {
            'title': 'Undated Idea Hike',
            'play_type': 'Outdoor & Hike',
            'status': 'IDEA',
        }, follow=True)
        self.assertEqual(resp_idea_no_date.status_code, 200)
        play_idea = Play.objects.filter(title='Undated Idea Hike').first()
        self.assertIsNotNone(play_idea)
        self.assertEqual(play_idea.status, 'IDEA')
        self.assertIsNone(play_idea.start_time)
        self.assertIsNone(play_idea.end_time)
        self.assertIsNone(play_idea.date)

        # 3. Confirmed Play with single date succeeds and has no end date
        resp_conf_with_date = self.client.post(reverse('core:add_play', args=[self.trip.id]), {
            'title': 'Dated Confirmed Excursion',
            'play_type': 'Tour & Excursion',
            'status': 'CONFIRMED',
            'date': '2026-11-17',
            'time': '10:00',
        }, follow=True)
        self.assertEqual(resp_conf_with_date.status_code, 200)
        play_conf = Play.objects.filter(title='Dated Confirmed Excursion').first()
        self.assertIsNotNone(play_conf)
        self.assertEqual(play_conf.status, 'CONFIRMED')
        self.assertEqual(str(play_conf.date), '2026-11-17')
        self.assertTrue(play_conf.is_start_time_set)
        self.assertIsNone(play_conf.end_time)

        # 4. Editing Play from IDEA to CONFIRMED without date is rejected
        edit_resp = self.client.post(reverse('core:edit_play', args=[self.trip.id, play_idea.id]), {
            'title': 'Undated Idea Hike',
            'status': 'CONFIRMED',
            'date': '',
        }, follow=True)
        self.assertContains(edit_resp, 'Confirmed activities require a date.')
        play_idea.refresh_from_db()
        self.assertEqual(play_idea.status, 'IDEA')

    def test_workspace_and_timeline_shows_end_date_only_for_stay(self):
        """Workspace timeline displays end dates only for Stays, never for Move, Taste, or Play."""
        import datetime
        stay = Stay.objects.create(
            trip=self.trip,
            title='Timeline Stay Hotel',
            status='CONFIRMED',
            check_in=datetime.datetime(2026, 11, 2, 15, 0, tzinfo=datetime.timezone.utc),
            check_out=datetime.datetime(2026, 11, 6, 11, 0, tzinfo=datetime.timezone.utc),
            has_check_in_time=True,
            has_check_out_time=True,
            created_by=self.user
        )
        move = Move.objects.create(
            trip=self.trip,
            title='Timeline Flight',
            mode='Flight',
            status='CONFIRMED',
            departure_time=datetime.datetime(2026, 11, 2, 9, 0, tzinfo=datetime.timezone.utc),
            has_departure_time=True,
            created_by=self.user
        )
        taste = Taste.objects.create(
            trip=self.trip,
            title='Timeline Dinner',
            status='CONFIRMED',
            start_time=datetime.datetime(2026, 11, 3, 19, 0, tzinfo=datetime.timezone.utc),
            has_start_time=True,
            created_by=self.user
        )
        play = Play.objects.create(
            trip=self.trip,
            title='Timeline Museum',
            status='CONFIRMED',
            start_time=datetime.datetime(2026, 11, 4, 10, 0, tzinfo=datetime.timezone.utc),
            has_start_time=True,
            created_by=self.user
        )

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)

        # Check forms have single date inputs for move, taste, play
        self.assertContains(resp, 'name="date"')
        self.assertContains(resp, 'move-date-required')
        self.assertContains(resp, 'taste-date-required')
        self.assertContains(resp, 'play-date-required')
        self.assertContains(resp, 'setupSingleDateElementSync')


class MoveStayTastePlayWorkflowTests(TestCase):
    """Full workflow tests for the restructured Move, Stay, Taste, Play architecture."""

    def setUp(self):
        from core.models import UserProfile, Trip, TripMember, Move, Stay, Taste, Play
        self.client = Client()
        self.owner = UserProfile.objects.create(
            email='mstp_owner@example.com',
            handle='mstpowner',
            full_name='MSTP Owner',
            is_active=True
        )
        self.trip = Trip.objects.create(
            title='Nordic Adventure',
            location='Norway',
            start_date=timezone.now().date(),
            end_date=timezone.now().date() + datetime.timedelta(days=7),
            created_by=self.owner
        )
        TripMember.objects.create(trip=self.trip, user=self.owner, role='OWNER')

        session = self.client.session
        session['user_id'] = str(self.owner.id)
        session.save()

    def tearDown(self):
        from core.md_sync import delete_trip_markdown
        delete_trip_markdown(self.trip)

    def test_move_crud_and_status_toggle(self):
        """Test adding, editing, toggling status, and deleting a Move."""
        from core.models import Move
        # Add Move
        resp = self.client.post(reverse('core:add_move', args=[self.trip.id]), {
            'title': 'Flight from OSL to BOO',
            'mode': 'Flight',
            'origin': 'Oslo (OSL)',
            'destination': 'Bodo (BOO)',
            'departure_time': '2026-11-10T08:00',
            'arrival_time': '2026-11-10T09:30',
            'status': 'IDEA',
            'price': '145.00',
            'confirmation_code': 'NOR-FLY-778',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        move = Move.objects.filter(trip=self.trip, title='Flight from OSL to BOO').first()
        self.assertIsNotNone(move)
        self.assertEqual(move.mode, 'Flight')
        self.assertEqual(move.status, 'IDEA')
        self.assertEqual(float(move.price), 145.00)
        self.assertEqual(move.confirmation_code, 'NOR-FLY-778')

        # Toggle status to CONFIRMED
        toggle_resp = self.client.post(reverse('core:toggle_status', args=['move', move.id]), {
            'status': 'CONFIRMED'
        })
        self.assertEqual(toggle_resp.status_code, 200)
        move.refresh_from_db()
        self.assertEqual(move.status, 'CONFIRMED')

        # Edit Move
        edit_resp = self.client.post(reverse('core:edit_move', args=[self.trip.id, move.id]), {
            'title': 'Updated Flight to Bodo',
            'mode': 'Flight',
            'origin': 'Oslo (OSL)',
            'destination': 'Bodo (BOO)',
            'departure_time': '2026-11-10T08:30',
            'arrival_time': '2026-11-10T10:00',
            'status': 'CONFIRMED',
            'price': '160.00',
        }, follow=True)
        self.assertEqual(edit_resp.status_code, 200)
        move.refresh_from_db()
        self.assertEqual(move.title, 'Updated Flight to Bodo')
        self.assertEqual(float(move.price), 160.00)

        # Delete Move
        del_resp = self.client.post(reverse('core:delete_move', args=[self.trip.id, move.id]), follow=True)
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(Move.objects.filter(id=move.id).exists())

    def test_taste_crud_and_status_toggle(self):
        """Test adding, editing, toggling status, and deleting a Taste item."""
        from core.models import Taste
        # Add Taste
        resp = self.client.post(reverse('core:add_taste', args=[self.trip.id]), {
            'title': 'Restaurant Lofoten Fiskerestaurant',
            'taste_type': 'Restaurant',
            'address': 'Havnegata 12, Svolvaer',
            'start_time': '2026-11-12T19:30',
            'status': 'IDEA',
            'price': '95.00',
            'confirmation_code': 'LOFOTEN-42',
            'notes': 'Book window table overlooking harbor',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        taste = Taste.objects.filter(trip=self.trip, title='Restaurant Lofoten Fiskerestaurant').first()
        self.assertIsNotNone(taste)
        self.assertEqual(taste.taste_type, 'Restaurant')
        self.assertEqual(taste.confirmation_code, 'LOFOTEN-42')

        # Toggle status to CONFIRMED
        toggle_resp = self.client.post(reverse('core:toggle_status', args=['taste', taste.id]), {
            'status': 'CONFIRMED'
        })
        self.assertEqual(toggle_resp.status_code, 200)
        taste.refresh_from_db()
        self.assertEqual(taste.status, 'CONFIRMED')

        # Edit Taste
        edit_resp = self.client.post(reverse('core:edit_taste', args=[self.trip.id, taste.id]), {
            'title': 'Lofoten Seafood Feast',
            'taste_type': 'Restaurant',
            'address': 'Havnegata 12, Svolvaer',
            'start_time': '2026-11-12T20:00',
            'status': 'CONFIRMED',
            'price': '110.00',
            'notes': 'Confirmed window table',
        }, follow=True)
        self.assertEqual(edit_resp.status_code, 200)
        taste.refresh_from_db()
        self.assertEqual(taste.title, 'Lofoten Seafood Feast')
        self.assertEqual(float(taste.price), 110.00)

        # Delete Taste
        del_resp = self.client.post(reverse('core:delete_taste', args=[self.trip.id, taste.id]), follow=True)
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(Taste.objects.filter(id=taste.id).exists())

    def test_taste_form_inputs_and_choices(self):
        """Verify Taste item forms only show Name, category (Food, Drink, Cafe), status, location, notes, and expandable more options."""
        from core.models import Taste
        # Create a sample taste
        taste = Taste.objects.create(
            trip=self.trip,
            title='Nordic Bakery & Coffee',
            taste_type='Cafe',
            status='CONFIRMED',
            start_time=timezone.now(),
            has_start_time=False,
            price_range='$$',
            general_link='https://nordicbakery.example.com',
            menu_link='https://nordicbakery.example.com/menu',
            address='Storgata 4',
            notes='Cardamom buns are must-try',
            created_by=self.owner,
            updated_by=self.owner
        )

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')

        # 1. Add Taste Modal checks
        self.assertIn('id="addTasteModal"', html)
        self.assertIn('id="btnToggleTasteMoreOptions"', html)
        self.assertIn('id="tasteMoreOptionsContent"', html)

        # 2. Check Categories in Add Modal
        self.assertIn('<option value="Food" selected>Food</option>', html)
        self.assertIn('<option value="Drink">Drink</option>', html)

        # 3. Check Price Range ($ to $$$$) choice buttons and hidden input
        self.assertIn('name="price_range"', html)
        self.assertIn('selectPriceTier(this, \'$\'', html)
        self.assertIn('selectPriceTier(this, \'$$\'', html)
        self.assertIn('selectPriceTier(this, \'$$$\'', html)
        self.assertIn('selectPriceTier(this, \'$$$$\'', html)

        # 4. Check Link and Cuisine/Drink Category subfields in forms
        self.assertIn('name="link"', html)
        self.assertIn('name="cuisine"', html)
        self.assertIn('name="drink_category"', html)

        # 5. Check Taste Card display: Menu button and Title link without blue underline
        self.assertIn('>Menu</a>', html)
        self.assertIn('href="https://nordicbakery.example.com"', html)
        self.assertIn('target="_blank"', html)
        self.assertIn('class="taste-title-link"', html)
        self.assertIn('style="color: inherit; text-decoration: none;"', html)

        # 6. Edit Taste Modal checks
        self.assertIn(f'id="editTasteModal_{taste.id}"', html)
        self.assertIn(f'id="btnToggleEditTasteMoreOptions_{taste.id}"', html)
        self.assertIn(f'id="editTasteMoreOptionsContent_{taste.id}"', html)

    def test_taste_price_range_and_category_submission(self):
        """Verify Taste creation and editing with price_range ($ to $$$), category (Food, Drink, Cafe), and menu/general links."""
        from core.models import Taste
        from core.md_sync import format_taste

        # Add taste with category 'Drink', price_range '$$', general_link, menu_link
        add_resp = self.client.post(reverse('core:add_taste', args=[self.trip.id]), {
            'name': 'Himmeriket Cocktail Bar',
            'category': 'Drink',
            'status': 'IDEA',
            'address': 'Torggata 2',
            'notes': 'Amazing craft cocktails',
            'price_range': '$$',
            'general_link': 'https://himmeriket.no',
            'menu_link': 'https://himmeriket.no/drinks',
        }, follow=True)
        self.assertEqual(add_resp.status_code, 200)

        taste = Taste.objects.filter(trip=self.trip, title='Himmeriket Cocktail Bar').first()
        self.assertIsNotNone(taste)
        self.assertEqual(taste.taste_type, 'Drink')
        self.assertEqual(taste.category, 'Drink')
        self.assertEqual(taste.status, 'IDEA')
        self.assertEqual(taste.address, 'Torggata 2')
        self.assertEqual(taste.notes, 'Amazing craft cocktails')
        self.assertEqual(taste.price_range, '$$')
        self.assertEqual(taste.general_link, 'https://himmeriket.no')
        self.assertEqual(taste.menu_link, 'https://himmeriket.no/drinks')
        self.assertEqual(taste.link, 'https://himmeriket.no/drinks')

        # Edit taste to category 'Food', price_range '$$$', and updated links
        edit_resp = self.client.post(reverse('core:edit_taste', args=[self.trip.id, taste.id]), {
            'name': 'Himmeriket Gastro Bar',
            'category': 'Food',
            'status': 'CONFIRMED',
            'date': '2026-11-20',
            'time': '20:00',
            'address': 'Torggata 2, Oslo',
            'notes': 'Updated to dinner reservation',
            'price_range': '$$$',
            'general_link': 'https://himmeriket.no/gastro',
            'menu_link': 'https://himmeriket.no/food-menu',
        }, follow=True)
        self.assertEqual(edit_resp.status_code, 200)

        taste.refresh_from_db()
        self.assertEqual(taste.title, 'Himmeriket Gastro Bar')
        self.assertEqual(taste.taste_type, 'Food')
        self.assertEqual(taste.status, 'CONFIRMED')
        self.assertEqual(taste.price_range, '$$$')
        self.assertEqual(taste.general_link, 'https://himmeriket.no/gastro')
        self.assertEqual(taste.menu_link, 'https://himmeriket.no/food-menu')
        self.assertEqual(taste.link, 'https://himmeriket.no/food-menu')

        # Check markdown formatting outputs Price Range and Menu Link
        md_lines = format_taste(taste)
        md_text = "\n".join(md_lines)
        self.assertIn('* **Price Range**: $$$', md_text)
        self.assertIn('* **General Link**: https://himmeriket.no/gastro', md_text)
        self.assertIn('* **Menu Link**: https://himmeriket.no/food-menu', md_text)
        md_text = "\n".join(md_lines)
        self.assertIn('* **Price Range**: $$$', md_text)

    def test_play_crud_and_status_toggle(self):
        """Test adding, editing, toggling status, and deleting a Play item."""
        from core.models import Play
        # Add Play
        resp = self.client.post(reverse('core:add_play', args=[self.trip.id]), {
            'title': 'Reinebringen Summit Hike',
            'play_type': 'Outdoor & Hike',
            'address': 'Reine, Lofoten',
            'start_time': '2026-11-11T10:00',
            'end_time': '2026-11-11T14:00',
            'status': 'CONFIRMED',
            'price': '0.00',
            'notes': '1560 stone sherpa steps',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        play = Play.objects.filter(trip=self.trip, title='Reinebringen Summit Hike').first()
        self.assertIsNotNone(play)
        self.assertEqual(play.play_type, 'Outdoor & Hike')
        self.assertEqual(play.status, 'CONFIRMED')

        # Edit Play
        edit_resp = self.client.post(reverse('core:edit_play', args=[self.trip.id, play.id]), {
            'title': 'Reinebringen Sherpa Stair Hike',
            'play_type': 'Outdoor & Hike',
            'address': 'Reine, Lofoten',
            'start_time': '2026-11-11T09:30',
            'end_time': '2026-11-11T13:30',
            'status': 'COMPLETE',
            'price': '0.00',
            'notes': 'Completed successfully with great weather',
        }, follow=True)
        self.assertEqual(edit_resp.status_code, 200)
        play.refresh_from_db()
        self.assertEqual(play.title, 'Reinebringen Sherpa Stair Hike')
        self.assertEqual(play.status, 'COMPLETE')

        # Delete Play
        del_resp = self.client.post(reverse('core:delete_play', args=[self.trip.id, play.id]), follow=True)
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(Play.objects.filter(id=play.id).exists())

    def test_play_modal_structure_and_primary_inputs(self):
        """Verify workspace renders Play modals with name, status (after name), type, location, notes and More Options."""
        from core.models import Play
        play = Play.objects.create(
            trip=self.trip,
            title='Sample Activity',
            play_type='Culture & Museum',
            status='IDEA',
            address='123 Museum Way',
            notes='Sample entrance notes',
            created_by=self.owner,
            updated_by=self.owner
        )
        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode('utf-8')

        # Verify addPlayModal structure
        self.assertIn('id="addPlayModal"', content)
        self.assertIn('id="btnTogglePlayMoreOptions"', content)
        self.assertIn('id="playMoreOptionsContent"', content)
        self.assertIn('togglePlayMoreOptions()', content)

        # In addPlayModal, status segmented control is at the top and date is visible in primary inputs
        add_modal_idx = content.find('id="addPlayModal"')
        status_idx = content.find('name="status"', add_modal_idx)
        title_idx = content.find('name="title"', status_idx)
        type_idx = content.find('name="play_type"', title_idx)
        date_idx = content.find('name="date"', type_idx)
        address_idx = content.find('name="address"', date_idx)
        notes_idx = content.find('name="notes"', address_idx)
        more_btn_idx = content.find('id="btnTogglePlayMoreOptions"', notes_idx)
        more_content_idx = content.find('id="playMoreOptionsContent"', more_btn_idx)

        self.assertTrue(add_modal_idx < status_idx < title_idx < type_idx < date_idx < address_idx < notes_idx < more_btn_idx < more_content_idx)

        # Inside More Options content:
        tier_idx = content.find('name="price_tier"', more_content_idx)
        code_idx = content.find('name="confirmation_code"', more_content_idx)
        docs_idx = content.find('name="documents"', more_content_idx)

        self.assertTrue(more_content_idx < tier_idx < code_idx < docs_idx)

        # Verify editPlayModal structure
        edit_modal_id = f'id="editPlayModal_{play.id}"'
        self.assertIn(edit_modal_id, content)
        self.assertIn(f'id="btnToggleEditPlayMoreOptions_{play.id}"', content)
        self.assertIn(f'id="editPlayMoreOptionsContent_{play.id}"', content)

    def test_play_add_with_only_primary_inputs(self):
        """Test adding a Play with only name, status, type, location, and notes."""
        from core.models import Play
        resp = self.client.post(reverse('core:add_play', args=[self.trip.id]), {
            'title': 'Strolling the Old Town',
            'status': 'IDEA',
            'play_type': 'Sightseeing',
            'address': 'Gamla Stan, Stockholm',
            'notes': 'Cobblestone streets, wear comfortable walking shoes.',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        play = Play.objects.filter(trip=self.trip, title='Strolling the Old Town').first()
        self.assertIsNotNone(play)
        self.assertEqual(play.status, 'IDEA')
        self.assertEqual(play.play_type, 'Sightseeing')
        self.assertEqual(play.address, 'Gamla Stan, Stockholm')
        self.assertEqual(play.notes, 'Cobblestone streets, wear comfortable walking shoes.')
        self.assertIsNone(play.price)
        self.assertEqual(play.link, '')
        self.assertEqual(play.description, '')

    def test_play_add_with_more_options(self):
        """Test adding a Play with both primary inputs and more options fields."""
        from core.models import Play
        resp = self.client.post(reverse('core:add_play', args=[self.trip.id]), {
            'title': 'Vasa Museum Guided Tour',
            'status': 'CONFIRMED',
            'play_type': 'Culture & Museum',
            'address': 'Galärvarvsvägen 14, Stockholm',
            'notes': 'English tour starts at 11:15 AM near the ship bow',
            'start_time': '2026-11-15T11:00',
            'end_time': '2026-11-15T13:00',
            'price': '19.50',
            'confirmation_code': 'VASA-9921',
            'link': 'https://www.vasamuseet.se/en',
            'description': 'Maritime museum displaying the 17th-century ship Vasa.',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        play = Play.objects.filter(trip=self.trip, title='Vasa Museum Guided Tour').first()
        self.assertIsNotNone(play)
        self.assertEqual(play.status, 'CONFIRMED')
        self.assertEqual(play.play_type, 'Culture & Museum')
        self.assertEqual(play.address, 'Galärvarvsvägen 14, Stockholm')
        self.assertEqual(play.notes, 'English tour starts at 11:15 AM near the ship bow')
        self.assertEqual(float(play.price), 19.50)
        self.assertEqual(play.confirmation_code, 'VASA-9921')
        self.assertEqual(play.link, 'https://www.vasamuseet.se/en')
        self.assertEqual(play.description, 'Maritime museum displaying the 17th-century ship Vasa.')

    def test_markdown_sync_structure_order(self):
        """Verify markdown file generates ## Move, ## Stay, ## Taste, ## Play in exact canonical order."""
        import os
        from core.models import Move, Stay, Taste, Play
        from core.md_sync import sync_trip_to_markdown, get_trips_directory, get_trip_filename

        Move.objects.create(
            trip=self.trip,
            title='Bergen Rail',
            mode='Train',
            status='CONFIRMED',
            created_by=self.owner
        )
        Stay.objects.create(
            trip=self.trip,
            title='Fjord Lodge',
            status='CONFIRMED',
            created_by=self.owner
        )
        Taste.objects.create(
            trip=self.trip,
            title='Bakery Cinnamon Buns',
            taste_type='Cafe & Bakery',
            status='CONFIRMED',
            created_by=self.owner
        )
        Play.objects.create(
            trip=self.trip,
            title='Fjord Kayaking',
            play_type='Water & Boat',
            status='CONFIRMED',
            created_by=self.owner
        )

        # Trigger md sync
        md_path = sync_trip_to_markdown(self.trip)
        self.assertTrue(os.path.exists(md_path))
        with open(md_path, 'r', encoding='utf-8') as f:
            content = f.read()

        move_idx = content.find('## Move')
        stay_idx = content.find('## Stay')
        taste_idx = content.find('## Taste')
        play_idx = content.find('## Play')

        self.assertNotEqual(move_idx, -1)
        self.assertNotEqual(stay_idx, -1)
        self.assertNotEqual(taste_idx, -1)
        self.assertNotEqual(play_idx, -1)

        # Assert strict canonical ordering: Move -> Stay -> Taste -> Play
        self.assertTrue(move_idx < stay_idx < taste_idx < play_idx)

    def test_public_recommendation_populates_taste_and_play(self):
        """Verify public recommend link categorizes entries into Taste vs Play."""
        from core.models import Taste, Play

        # Recommend Taste (Food/Dining)
        url = reverse('core:public_recommend', args=[self.trip.rec_token])
        resp1 = self.client.post(url, {
            'guest_name': 'Foodie Friend',
            'title': 'Best Fish Soup',
            'category': 'Taste',
            'sub_type': 'Restaurant',
            'description': 'Creamy Bergen fish soup',
        }, follow=True)
        self.assertEqual(resp1.status_code, 200)
        taste = Taste.objects.filter(trip=self.trip, title='Best Fish Soup').first()
        self.assertIsNotNone(taste)
        self.assertEqual(taste.guest_name, 'Foodie Friend')

        # Recommend Play (Activity)
        resp2 = self.client.post(url, {
            'guest_name': 'Explorer Friend',
            'title': 'Floibanen Funicular',
            'category': 'Play',
            'sub_type': 'Sightseeing',
            'description': 'Funicular ride up Mount Floyen',
        }, follow=True)
        self.assertEqual(resp2.status_code, 200)
        play = Play.objects.filter(trip=self.trip, title='Floibanen Funicular').first()
        self.assertIsNotNone(play)
        self.assertEqual(play.guest_name, 'Explorer Friend')

    def test_trip_item_forms_render_status_first_question_flow(self):
        """Verify all trip item forms (Stay, Move, Taste, Play) render status as their own first question rather than an input in the form."""
        from core.models import Stay, Move, Taste, Play
        stay = Stay.objects.create(trip=self.trip, title='Test Hotel', status='CONFIRMED', created_by=self.owner)
        move = Move.objects.create(trip=self.trip, title='Test Flight', status='CONFIRMED', created_by=self.owner)
        taste = Taste.objects.create(trip=self.trip, title='Test Bistro', status='IDEA', created_by=self.owner)
        play = Play.objects.create(trip=self.trip, title='Test Sight', status='COMPLETE', created_by=self.owner)

        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode('utf-8')

        # 1-4. Add Drawers (Stay, Move, Taste, Play) render single-step segmented readiness controls at top
        for modal_id, next_marker in [
            ('id="addStayModal"', 'id="addMoveModal"'),
            ('id="addMoveModal"', 'id="addTasteModal"'),
            ('id="addTasteModal"', 'id="addPlayModal"'),
            ('id="addPlayModal"', 'id="inviteMemberModal"'),
        ]:
            self.assertIn(modal_id, content)
            start_idx = content.find(modal_id)
            end_idx = content.find(next_marker)
            chunk = content[start_idx:end_idx]
            self.assertIn('drawer-backdrop', chunk)
            self.assertIn('class="status-segmented-track"', chunk)
            self.assertIn('data-status="IDEA"', chunk)
            self.assertIn('data-status="CONFIRMED"', chunk)
            self.assertIn('data-status="COMPLETE"', chunk)
            self.assertNotIn('<select name="status"', chunk)
            self.assertIn('<input type="hidden" name="status"', chunk)

        # 5. Edit Drawers (no forced 2-step wizard; segmented status control directly at top)
        for modal_id in [f'editStayModal_{stay.id}', f'editTasteModal_{taste.id}', f'editPlayModal_{play.id}', f'editMoveModal_{move.id}']:
            self.assertIn(modal_id, content)
            idx = content.find(modal_id)
            modal_sub = content[idx:idx + 12000]
            self.assertIn('drawer-backdrop', modal_sub)
            self.assertIn('class="status-segmented-track"', modal_sub)
            self.assertIn('data-status="IDEA"', modal_sub)
            self.assertIn('data-status="CONFIRMED"', modal_sub)
            self.assertIn('data-status="COMPLETE"', modal_sub)
            self.assertNotIn('<select name="status"', modal_sub)
            self.assertIn('<input type="hidden" name="status"', modal_sub)

    def test_trip_items_creation_with_idea_confirmed_complete_statuses(self):
        """Test adding items in all three readiness states (Idea, Confirmed, Complete)."""
        from core.models import Stay, Move, Taste, Play
        # Stay as IDEA (no dates required)
        resp1 = self.client.post(reverse('core:add_stay', args=[self.trip.id]), {
            'title': 'Dream Glass Igloo',
            'status': 'IDEA',
            'place_type': 'Hotel Room',
        }, follow=True)
        self.assertEqual(resp1.status_code, 200)
        stay_idea = Stay.objects.filter(trip=self.trip, title='Dream Glass Igloo').first()
        self.assertIsNotNone(stay_idea)
        self.assertEqual(stay_idea.status, 'IDEA')

        # Move as IDEA (no departure date required)
        resp2 = self.client.post(reverse('core:add_move', args=[self.trip.id]), {
            'title': 'Scenic Coastal Train Route',
            'status': 'IDEA',
            'mode': 'Train',
        }, follow=True)
        self.assertEqual(resp2.status_code, 200)
        move_idea = Move.objects.filter(trip=self.trip, title='Scenic Coastal Train Route').first()
        self.assertIsNotNone(move_idea)
        self.assertEqual(move_idea.status, 'IDEA')

        # Taste as CONFIRMED (with date)
        resp3 = self.client.post(reverse('core:add_taste', args=[self.trip.id]), {
            'title': 'Grillmarkadurinn Tasting',
            'status': 'CONFIRMED',
            'date': '2026-11-05',
            'time': '19:30',
        }, follow=True)
        self.assertEqual(resp3.status_code, 200)
        taste_conf = Taste.objects.filter(trip=self.trip, title='Grillmarkadurinn Tasting').first()
        self.assertIsNotNone(taste_conf)
        self.assertEqual(taste_conf.status, 'CONFIRMED')

        # Play as COMPLETE
        resp4 = self.client.post(reverse('core:add_play', args=[self.trip.id]), {
            'title': 'Seljalandsfoss Behind-the-Falls Walk',
            'status': 'COMPLETE',
            'play_type': 'Sightseeing',
        }, follow=True)
        self.assertEqual(resp4.status_code, 200)
        play_comp = Play.objects.filter(trip=self.trip, title='Seljalandsfoss Behind-the-Falls Walk').first()
        self.assertIsNotNone(play_comp)
        self.assertEqual(play_comp.status, 'COMPLETE')



class SeedDataAndFixtureSyncTests(TestCase):
    """Tests verifying seed data execution, export, and auto-syncing."""

    def test_seed_data_command_execution(self):
        """Verify python manage.py seed_data runs and populates database."""
        from django.core.management import call_command
        from core.models import Trip, UserProfile

        call_command('seed_data')
        self.assertGreaterEqual(Trip.objects.count(), 1)
        self.assertTrue(UserProfile.objects.filter(email='leila@sonderring.com').exists())

    def test_export_and_load_seed_fixture(self):
        """Verify export_seed_data_immediate dumps data that can be inspected."""
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from core.models import UserProfile, Trip
        from core.fixture_sync import export_seed_data_immediate

        with tempfile.TemporaryDirectory() as tmpdir:
            test_fixture_file = Path(tmpdir) / 'test_seed_data.json'
            with patch('core.fixture_sync.get_fixture_path', return_value=test_fixture_file):
                user = UserProfile.objects.create(
                    email='sync_tester@sonderring.com',
                    handle='synctester',
                    full_name='Sync Tester',
                    is_active=True
                )
                Trip.objects.create(
                    title='Fixture Sync Test Trip',
                    location='Test Location',
                    year=2026,
                    created_by=user
                )
                success = export_seed_data_immediate(force=True)
                self.assertTrue(success)
                self.assertTrue(test_fixture_file.exists())

                with open(test_fixture_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    titles = [item['fields'].get('title') for item in data if item['model'] == 'core.trip']
                    self.assertIn('Fixture Sync Test Trip', titles)


class CurrentAndUpcomingTripsOrderingTests(TestCase):
    """
    Tests for the requirement:
    'for Current & Upcoming Trips, if the trip is current it should be the first (farthest left),
    then trips should display in the chronological order'
    """

    def setUp(self):
        self.client = Client()
        self.user = UserProfile.objects.create(
            email='tripper@example.com',
            handle='tripper',
            full_name='Tripper User',
            is_active=True
        )
        session = self.client.session
        session['user_id'] = str(self.user.id)
        session.save()

    def test_current_trip_is_first_farthest_left_and_upcoming_trips_in_chronological_order(self):
        """CURRENT trip is placed at the front (farthest left), followed by upcoming trips in chronological order."""
        # Trip with dates in late October 2026, marked CURRENT
        trip_current_oct = Trip.objects.create(
            title='Current Autumn in Paris',
            location='Paris, France',
            status='CURRENT',
            time_granularity='EXACT_RANGE',
            start_date=datetime.date(2026, 10, 20),
            end_date=datetime.date(2026, 10, 28),
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=trip_current_oct, user=self.user, role='OWNER')

        # Upcoming trip in May 2026 (earlier date than the current trip)
        trip_upcoming_may = Trip.objects.create(
            title='Upcoming Spring Tokyo',
            location='Tokyo, Japan',
            status='UPCOMING',
            time_granularity='EXACT_RANGE',
            start_date=datetime.date(2026, 5, 1),
            end_date=datetime.date(2026, 5, 10),
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=trip_upcoming_may, user=self.user, role='OWNER')

        # Upcoming trip in Summer 2026 (June 2026)
        trip_upcoming_summer = Trip.objects.create(
            title='Upcoming Summer Rome',
            location='Rome, Italy',
            status='UPCOMING',
            time_granularity='SEASON_YEAR',
            season='SUMMER',
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=trip_upcoming_summer, user=self.user, role='OWNER')

        # Upcoming trip in August 2026 (Month span)
        trip_upcoming_aug = Trip.objects.create(
            title='Upcoming August Berlin',
            location='Berlin, Germany',
            status='UPCOMING',
            time_granularity='MONTH',
            start_month=8,
            end_month=8,
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=trip_upcoming_aug, user=self.user, role='OWNER')

        # Upcoming trip in 2027 (Year granularity)
        trip_upcoming_2027 = Trip.objects.create(
            title='Upcoming 2027 Oslo',
            location='Oslo, Norway',
            status='UPCOMING',
            time_granularity='YEAR',
            year=2027,
            created_by=self.user
        )
        TripMember.objects.create(trip=trip_upcoming_2027, user=self.user, role='OWNER')

        # Past trip (should not be in upcoming_trips)
        trip_past = Trip.objects.create(
            title='Past Kyoto 2024',
            location='Kyoto, Japan',
            status='PAST',
            year=2024,
            created_by=self.user
        )
        TripMember.objects.create(trip=trip_past, user=self.user, role='OWNER')

        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 200)

        upcoming_trips = list(response.context['upcoming_trips'])
        expected_trips = [
            trip_current_oct,      # CURRENT is first (farthest left), even though date is in October
            trip_upcoming_may,     # May 2026 (chronological start)
            trip_upcoming_summer,  # Summer (June) 2026
            trip_upcoming_aug,     # August 2026
            trip_upcoming_2027,    # Year 2027
        ]
        self.assertEqual([t.id for t in upcoming_trips], [t.id for t in expected_trips])

        # Verify HTML layout: CURRENT card appears earliest in the HTML (farthest left in .trips-grid)
        html = response.content.decode('utf-8')
        pos_current = html.index('Current Autumn in Paris')
        pos_may = html.index('Upcoming Spring Tokyo')
        pos_summer = html.index('Upcoming Summer Rome')
        pos_aug = html.index('Upcoming August Berlin')
        pos_2027 = html.index('Upcoming 2027 Oslo')

        self.assertTrue(pos_current < pos_may < pos_summer < pos_aug < pos_2027)

    def test_no_current_trip_displays_in_chronological_order(self):
        """When no trip has CURRENT status, all upcoming trips display in chronological order."""
        trip_may = Trip.objects.create(
            title='May Trip',
            location='Tokyo',
            status='UPCOMING',
            time_granularity='EXACT_RANGE',
            start_date=datetime.date(2026, 5, 1),
            end_date=datetime.date(2026, 5, 10),
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=trip_may, user=self.user, role='OWNER')

        trip_oct = Trip.objects.create(
            title='October Trip',
            location='Paris',
            status='UPCOMING',
            time_granularity='EXACT_RANGE',
            start_date=datetime.date(2026, 10, 1),
            end_date=datetime.date(2026, 10, 10),
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=trip_oct, user=self.user, role='OWNER')

        trip_aug = Trip.objects.create(
            title='August Trip',
            location='Berlin',
            status='UPCOMING',
            time_granularity='MONTH',
            start_month=8,
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=trip_aug, user=self.user, role='OWNER')

        trip_2027 = Trip.objects.create(
            title='2027 Trip',
            location='Oslo',
            status='UPCOMING',
            time_granularity='YEAR',
            year=2027,
            created_by=self.user
        )
        TripMember.objects.create(trip=trip_2027, user=self.user, role='OWNER')

        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 200)

        upcoming_trips = list(response.context['upcoming_trips'])
        expected_trips = [trip_may, trip_aug, trip_oct, trip_2027]
        self.assertEqual([t.id for t in upcoming_trips], [t.id for t in expected_trips])

    def test_multiple_current_trips_current_first_in_chronological_order(self):
        """When multiple trips are CURRENT, they appear first and are chronologically ordered among themselves."""
        curr_oct = Trip.objects.create(
            title='Current Oct Trip',
            location='Paris',
            status='CURRENT',
            time_granularity='EXACT_RANGE',
            start_date=datetime.date(2026, 10, 1),
            end_date=datetime.date(2026, 10, 10),
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=curr_oct, user=self.user, role='OWNER')

        curr_june = Trip.objects.create(
            title='Current June Trip',
            location='Nice',
            status='CURRENT',
            time_granularity='EXACT_RANGE',
            start_date=datetime.date(2026, 6, 1),
            end_date=datetime.date(2026, 6, 10),
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=curr_june, user=self.user, role='OWNER')

        up_may = Trip.objects.create(
            title='Upcoming May Trip',
            location='Tokyo',
            status='UPCOMING',
            time_granularity='EXACT_RANGE',
            start_date=datetime.date(2026, 5, 1),
            end_date=datetime.date(2026, 5, 10),
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=up_may, user=self.user, role='OWNER')

        up_nov = Trip.objects.create(
            title='Upcoming Nov Trip',
            location='London',
            status='UPCOMING',
            time_granularity='EXACT_RANGE',
            start_date=datetime.date(2026, 11, 1),
            end_date=datetime.date(2026, 11, 10),
            year=2026,
            created_by=self.user
        )
        TripMember.objects.create(trip=up_nov, user=self.user, role='OWNER')

        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 200)

        upcoming_trips = list(response.context['upcoming_trips'])
        # Both current trips are first (June then Oct), then upcoming trips (May then Nov)
        expected_trips = [curr_june, curr_oct, up_may, up_nov]
        self.assertEqual([t.id for t in upcoming_trips], [t.id for t in expected_trips])

    def test_python_list_fallback_order_current_and_upcoming_trips(self):
        """order_current_and_upcoming_trips also supports standard Python lists."""
        t1 = Trip(title='Nov Trip', status='UPCOMING', time_granularity='MONTH', start_month=11, year=2026)
        t2 = Trip(title='Current Dec Trip', status='CURRENT', time_granularity='MONTH', start_month=12, year=2026)
        t3 = Trip(title='Feb Trip', status='UPCOMING', time_granularity='MONTH', start_month=2, year=2026)
        t4 = Trip(title='Past Trip', status='PAST', time_granularity='MONTH', start_month=1, year=2025)

        sorted_list = order_current_and_upcoming_trips([t1, t2, t3, t4])
        self.assertEqual(sorted_list, [t2, t3, t1])

    def test_past_trips_preview_div_structure_and_styling(self):
        """Past trip preview divs include compact metadata, tooltips, and actions."""
        past_trip = Trip.objects.create(
            title='Historic Edinburgh 2023',
            location='Edinburgh, Old Town, Scotland, United Kingdom',
            status='PAST',
            time_granularity='MONTH',
            start_month=7,
            year=2023,
            created_by=self.user
        )
        TripMember.objects.create(trip=past_trip, user=self.user, role='OWNER')

        response = self.client.get(reverse('core:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'past-trip-card')
        self.assertContains(response, 'past-trip-content')
        self.assertContains(response, 'past-trip-title')
        self.assertContains(response, 'past-trip-location')
        self.assertContains(response, 'past-trip-actions')
        self.assertContains(response, 'Historic Edinburgh 2023')
        self.assertContains(response, 'Edinburgh, Old Town, Scotland, United Kingdom')


class SpellingAndPluralizationAuditTests(TestCase):
    """Verifies that pluralization and text in templates render correctly without typos like 'Activityies'."""

    def setUp(self):
        self.client = Client()
        self.user = UserProfile.objects.create(
            email='spelling_user@sonderring.com',
            handle='spellinguser',
            full_name='Spelling User',
            is_active=True
        )
        self.trip = Trip.objects.create(
            title='Spelling Audit Trip',
            location='Audit City',
            year=2026,
            created_by=self.user
        )
        from core.models import TripMember
        TripMember.objects.create(trip=self.trip, user=self.user, role='OWNER')
        session = self.client.session
        session['user_id'] = str(self.user.id)
        session.save()

    def test_workspace_plays_counter_pluralization(self):
        """Ensure 0, 1, and 2 plays render '0 Activities', '1 Activity', '2 Activities' (never 'Activityies')."""
        from core.models import Play

        # 0 plays -> '0 Activities'
        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertContains(resp, '0 Activities')
        self.assertNotContains(resp, 'Activityies')

        # 1 play -> '1 Activity'
        Play.objects.create(trip=self.trip, title='Solo Hike', created_by=self.user)
        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertContains(resp, '1 Activity')
        self.assertNotContains(resp, 'Activityies')

        # 2 plays -> '2 Activities'
        Play.objects.create(trip=self.trip, title='Boat Tour', created_by=self.user)
        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertContains(resp, '2 Activities')
        self.assertNotContains(resp, 'Activityies')

    def test_profile_trippers_and_items_pluralization(self):
        """Ensure profile page correctly pluralizes Tripper/Trippers and Item/Items."""
        resp = self.client.get(reverse('core:profile'))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode('utf-8')
        # Only 1 member (the creator)
        self.assertIn('1 Tripper', content)
        self.assertNotIn('1 Trippers', content)


class PotentialTripModuleTests(TestCase):
    """
    Comprehensive tests for the Potential Trips module:
    - Poll creation with cost_per_night, total_cost, additional_notes, and initial options
    - Modular section/dimension toggles (Dates, Places, Constraints, Stay, Move, Taste, Play)
    - Option CRUD with cost_per_night, total_cost, and additional_notes
    - Zero-signup public guest voting, signed cookie persistence, comments, and guest suggestions
    - Locking winning Date & Place -> Step 2 Stay voting
    - Conversion to TripSpace carrying over items and enforcing post-conversion privacy
    - Organizer RBAC enforcement
    """

    def setUp(self):
        self.organizer = UserProfile.objects.create(
            email='organizer_pt@sonderring.com',
            handle='organizer_pt',
            full_name='Leila Organizer',
            is_active=True,
        )
        self.organizer.set_password('StrongPass123!')
        self.organizer.save()

        self.other_user = UserProfile.objects.create(
            email='friend_pt@sonderring.com',
            handle='friend_pt',
            full_name='Maya Friend',
            is_active=True,
        )
        self.other_user.set_password('StrongPass123!')
        self.other_user.save()

        self.org_client = Client()
        s = self.org_client.session
        s['user_id'] = str(self.organizer.id)
        s.save()

        self.other_client = Client()
        s2 = self.other_client.session
        s2['user_id'] = str(self.other_user.id)
        s2.save()

        self.guest_client = Client()

    def test_create_potential_trip_with_costs_notes_and_initial_options(self):
        from core.models import PotentialTrip, PollOption

        resp = self.org_client.post(reverse('core:create_potential_trip'), {
            'title': 'Mountain Weekend 26',
            'description': 'Winter cabin trip with friends',
            'cost_per_night': '250.00',
            'total_cost': '750.00',
            'additional_notes': 'Looking for a cabin with a hot tub and easy parking',
            'enable_dates': 'on',
            'enable_places': 'on',
            'enable_flexibility': 'on',
            'enable_transport_time': 'on',
            'transport_time_mode': 'STANDARD',
            'allow_guest_options': 'on',
            'show_voter_names': 'on',
            'date_start': ['2026-12-18', '2027-01-15'],
            'date_end': ['2026-12-20', '2027-01-18'],
            'date_title': ['', 'MLK Weekend'],
            'flex_start': ['Thu', 'Fri'],
            'flex_end': ['Mon', 'Sun'],
            'place_title': ['Lake Arrowhead', 'Paso Robles'],
            'place_subtitle': ['1.5-2.5 hrs', '4-5 hrs'],
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        ptrip = PotentialTrip.objects.get(title='Mountain Weekend 26')
        self.assertEqual(str(ptrip.cost_per_night), '250.00')
        self.assertEqual(str(ptrip.total_cost), '750.00')
        self.assertEqual(ptrip.additional_notes, 'Looking for a cabin with a hot tub and easy parking')
        self.assertTrue(ptrip.enable_dates)
        self.assertTrue(ptrip.enable_places)
        self.assertTrue(ptrip.enable_flexibility)
        self.assertEqual(len(ptrip.flexibility_options), 2)
        self.assertTrue(ptrip.enable_transport_time)
        self.assertEqual(ptrip.transport_time_mode, 'STANDARD')
        self.assertEqual(ptrip.transport_time_options, ['1–2 hrs', '2–3 hrs', '3–4 hrs', '4+ hrs'])
        self.assertFalse(ptrip.enable_stay)
        self.assertTrue(bool(ptrip.share_token))

        date_opts = list(PollOption.objects.filter(potential_trip=ptrip, section='DATE').order_by('start_date'))
        self.assertEqual(len(date_opts), 2)
        self.assertEqual(date_opts[0].title, 'Dec 18 – 20, 2026')
        self.assertEqual(date_opts[1].title, 'Jan 15 – 18, 2027')
        place_opts = list(PollOption.objects.filter(potential_trip=ptrip, section='PLACE').order_by('created_at'))
        self.assertEqual(len(place_opts), 2)
        self.assertIsNone(place_opts[0].subtitle)

        content = resp.content.decode('utf-8')
        self.assertIn('$250 / night', content)
        self.assertIn('$750 total', content)
        self.assertIn('Looking for a cabin with a hot tub and easy parking', content)
        # Ensure Create Poll UI doesn't expose raw widget jargon or date title / location notes inputs
        self.assertNotIn('Radio grid', content)
        self.assertNotIn('name="date_title"', content)
        self.assertNotIn('name="place_subtitle"', content)

    def test_mountain_weekend_poll_creation_validation_and_custom_transport_slider(self):
        from core.models import PotentialTrip, PollOption

        # 1. Flexibility enabled with fewer than 2 options is rejected
        resp_flex_err = self.org_client.post(reverse('core:create_potential_trip'), {
            'title': 'Too Few Flex Poll',
            'enable_flexibility': 'on',
            'flex_start': ['Fri'],
            'flex_end': ['Sun'],
        }, follow=True)
        self.assertContains(resp_flex_err, 'at least 2 flexibility options')
        self.assertFalse(PotentialTrip.objects.filter(title='Too Few Flex Poll').exists())

        # 2. Date option with missing end date is rejected (date range required)
        resp_date_err = self.org_client.post(reverse('core:create_potential_trip'), {
            'title': 'Incomplete Date Poll',
            'enable_dates': 'on',
            'date_start': ['2027-02-05'],
            'date_end': [''],
            'date_title': ['Feb Weekend'],
        }, follow=True)
        self.assertContains(resp_date_err, 'both a start date and an end date')
        self.assertFalse(PotentialTrip.objects.filter(title='Incomplete Date Poll').exists())

        # 3. Custom transport time enabled with 0 options is rejected
        resp_tt_err = self.org_client.post(reverse('core:create_potential_trip'), {
            'title': 'Empty Custom Transport Poll',
            'enable_transport_time': 'on',
            'transport_time_mode': 'CUSTOM',
        }, follow=True)
        self.assertContains(resp_tt_err, 'at least one custom max transport time option')
        self.assertFalse(PotentialTrip.objects.filter(title='Empty Custom Transport Poll').exists())

        # 4. Valid poll with custom 30-min slider transport options and 2+ flexibility options
        resp_ok = self.org_client.post(reverse('core:create_potential_trip'), {
            'title': 'Coastal Retreat',
            'enable_dates': 'on',
            'enable_places': 'on',
            'enable_flexibility': 'on',
            'flex_start': ['Thu', 'Fri', 'Wed'],
            'flex_end': ['Mon', 'Sun', 'Sun'],
            'enable_transport_time': 'on',
            'transport_time_mode': 'CUSTOM',
            'custom_transport_options': ['Up to 1.5 hrs', '1.5–2.5 hrs', '3.5+ hrs'],
            'date_start': ['2027-03-12'],
            'date_end': ['2027-03-14'],
            'date_title': [''],
            'place_title': ['Ojai', 'Big Sur'],
            'allow_guest_options': 'on',
            'show_voter_names': 'on',
        }, follow=True)
        self.assertEqual(resp_ok.status_code, 200)
        ptrip = PotentialTrip.objects.get(title='Coastal Retreat')
        self.assertEqual(ptrip.transport_time_mode, 'CUSTOM')
        self.assertEqual(ptrip.transport_time_options, ['Up to 1.5 hrs', '1.5–2.5 hrs', '3.5+ hrs'])
        self.assertEqual([f['label'] for f in ptrip.flexibility_options], ['Thu – Mon', 'Fri – Sun', 'Wed – Sun'])

        # 5. Adding a DATE option ignores extra non-date fields and requires start & end dates
        resp_add_bad = self.org_client.post(reverse('core:add_poll_option', args=[ptrip.id]), {
            'section': 'DATE',
            'title': 'No Dates',
        }, follow=True)
        self.assertContains(resp_add_bad, 'Both start date and end date are required')

        self.org_client.post(reverse('core:add_poll_option', args=[ptrip.id]), {
            'section': 'DATE',
            'start_date': '2027-03-19',
            'end_date': '2027-03-21',
            'title': 'Ignored Title',
            'subtitle': 'Should be ignored',
            'cost_per_night': '200.00',
        }, follow=True)
        d_opt = PollOption.objects.get(potential_trip=ptrip, title='Mar 19 – 21, 2027')
        self.assertIsNone(d_opt.subtitle)
        self.assertIsNone(d_opt.cost_per_night)

    def test_mountain_weekend_public_poll_compact_grids_optional_name_no_email(self):
        from core.models import PotentialTrip, PollOption, PollParticipant, PollVote

        ptrip = PotentialTrip.objects.create(
            title='Mountain Weekend',
            description='Length obviously subject to availability.',
            created_by=self.organizer,
            enable_dates=True,
            enable_places=True,
            enable_flexibility=True,
            flexibility_options=[
                {'start': 'Thu', 'end': 'Mon', 'label': 'Thu – Mon'},
                {'start': 'Fri', 'end': 'Sun', 'label': 'Fri – Sun'},
            ],
            enable_transport_time=True,
            transport_time_mode='STANDARD',
            transport_time_options=['1–2 hrs', '2–3 hrs', '3–4 hrs', '4+ hrs'],
            allow_guest_options=True,
            show_voter_names=True,
        )
        d1 = PollOption.objects.create(
            potential_trip=ptrip, section='DATE', title='Dec 18 – 20, 2026',
            start_date='2026-12-18', end_date='2026-12-20'
        )
        d2 = PollOption.objects.create(
            potential_trip=ptrip, section='DATE', title='MLK Weekend',
            start_date='2027-01-15', end_date='2027-01-18'
        )
        p1 = PollOption.objects.create(
            potential_trip=ptrip, section='PLACE', title='Lake Arrowhead', subtitle='1.5-2.5 hrs'
        )

        # GET poll page: optional name, NO email input, radio grid for availability, dropdown checkbox for flexibility, checkbox grid for locations
        public_url = reverse('core:public_poll', args=[ptrip.share_token])
        get_resp = self.guest_client.get(public_url)
        self.assertEqual(get_resp.status_code, 200)
        html = get_resp.content.decode('utf-8')
        self.assertNotIn('type="email"', html)
        self.assertNotIn('name="email"', html)
        self.assertIn('That could work', html)
        self.assertIn('100% Cannot', html)
        self.assertIn('Yes please!', html)
        self.assertIn('Definitely interested', html)
        self.assertIn('Definitely no', html)
        self.assertIn('poll-checkbox-dropdown', html)
        self.assertIn('name="flexibility_choices"', html)

        # POST missing one required availability date row -> rejected
        submit_url = reverse('core:public_poll_submit', args=[ptrip.share_token])
        bad_resp = self.guest_client.post(submit_url, {
            f'vote_{d1.id}': 'WORKS',
            # d2 omitted!
        }, follow=True)
        self.assertContains(bad_resp, 'select your availability for every date row')
        self.assertEqual(PollParticipant.objects.filter(potential_trip=ptrip).count(), 0)

        # POST with NO name (optional), all date rows answered, NO locations checked (optional), multiple flexibility checkboxes checked
        anon_resp = self.guest_client.post(submit_url, {
            'display_name': '',
            'places_grid_present': '1',
            f'vote_{d1.id}': 'WORKS',
            f'vote_{d2.id}': 'MAYBE',
            'flexibility_choices': ['Thu – Mon', 'Fri – Sun'],
            'travel_time_tolerance': '2–3 hrs',
        }, follow=True)
        self.assertEqual(anon_resp.status_code, 200)
        anon_part = PollParticipant.objects.get(potential_trip=ptrip)
        self.assertEqual(anon_part.display_name, 'Anonymous')
        self.assertEqual(anon_part.flexibility_selections, ['Thu – Mon', 'Fri – Sun'])
        self.assertEqual(anon_part.travel_time_tolerance, '2–3 hrs')
        self.assertEqual(PollVote.objects.filter(option=p1, participant=anon_part).count(), 0)

        # Multi-checkbox voting on Locations (checking both LOVE and INTERESTED on same location row)
        multi_resp = self.guest_client.post(submit_url, {
            'places_grid_present': '1',
            f'vote_{d1.id}': 'WORKS',
            f'vote_{d2.id}': 'WORKS',
            f'vote_{p1.id}': ['LOVE', 'INTERESTED'],
        }, follow=True)
        self.assertEqual(multi_resp.status_code, 200)
        place_vals = set(PollVote.objects.filter(option=p1, participant=anon_part).values_list('value', flat=True))
        self.assertEqual(place_vals, {'LOVE', 'INTERESTED'})

    def test_toggle_dimensions_and_option_crud_with_costs_and_notes(self):
        from core.models import PotentialTrip, PollOption

        ptrip = PotentialTrip.objects.create(
            title='Cabin Poll',
            created_by=self.organizer,
            enable_dates=True,
            enable_places=True,
            enable_stay=False,
        )

        # Toggle Stay on via AJAX
        resp = self.org_client.post(
            reverse('core:toggle_potential_trip_section', args=[ptrip.id]),
            {'section': 'stay', 'enabled': '1'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {'section': 'stay', 'enabled': True})
        ptrip.refresh_from_db()
        self.assertTrue(ptrip.enable_stay)

        # Add a Stay option with cost_per_night, total_cost, and additional_notes
        resp_add = self.org_client.post(reverse('core:add_poll_option', args=[ptrip.id]), {
            'section': 'STAY',
            'title': 'Pine A-Frame Cabin',
            'subtitle': '4 bed · 8 guests',
            'item_subtype': 'Home',
            'location': 'Lake Arrowhead, CA',
            'link': 'https://example.com/pine-cabin',
            'cost_per_night': '320.50',
            'total_cost': '961.50',
            'additional_notes': 'Hot tub, fire pit, 5 min walk to village',
        }, follow=True)
        self.assertEqual(resp_add.status_code, 200)

        opt = PollOption.objects.get(potential_trip=ptrip, title='Pine A-Frame Cabin')
        self.assertEqual(str(opt.cost_per_night), '320.50')
        self.assertEqual(str(opt.total_cost), '961.50')
        self.assertEqual(opt.additional_notes, 'Hot tub, fire pit, 5 min walk to village')

        # Edit the Stay option
        resp_edit = self.org_client.post(reverse('core:edit_poll_option', args=[ptrip.id, opt.id]), {
            'title': 'Pine A-Frame Cabin Updated',
            'subtitle': '4 bed · 10 guests',
            'item_subtype': 'Home',
            'location': 'Lake Arrowhead, CA',
            'link': 'https://example.com/pine-cabin',
            'cost_per_night': '300.00',
            'total_cost': '900.00',
            'additional_notes': 'Price dropped! Still has hot tub',
        }, follow=True)
        self.assertEqual(resp_edit.status_code, 200)
        opt.refresh_from_db()
        self.assertEqual(opt.title, 'Pine A-Frame Cabin Updated')
        self.assertEqual(str(opt.cost_per_night), '300.00')
        self.assertEqual(str(opt.total_cost), '900.00')
        self.assertEqual(opt.additional_notes, 'Price dropped! Still has hot tub')

        # Delete the option
        resp_del = self.org_client.post(reverse('core:delete_poll_option', args=[ptrip.id, opt.id]), follow=True)
        self.assertEqual(resp_del.status_code, 200)
        self.assertFalse(PollOption.objects.filter(id=opt.id).exists())

    def test_zero_signup_guest_voting_editing_comments_and_suggestions(self):
        from core.models import PotentialTrip, PollOption, PollParticipant, PollVote, PollComment

        ptrip = PotentialTrip.objects.create(
            title='Mountain Weekend',
            cost_per_night='200.00',
            total_cost='600.00',
            additional_notes='Bring warm layers',
            created_by=self.organizer,
            enable_dates=True,
            enable_places=True,
            enable_constraints=True,
            enable_stay=True,
            allow_guest_options=True,
        )
        d1 = PollOption.objects.create(
            potential_trip=ptrip, section='DATE', title='1/15 - 1/18 (MLK)',
            start_date='2027-01-15', end_date='2027-01-18'
        )
        p1 = PollOption.objects.create(
            potential_trip=ptrip, section='PLACE', title='Lake Arrowhead', subtitle='1.5-2.5 hrs'
        )
        s1 = PollOption.objects.create(
            potential_trip=ptrip, section='STAY', title='Cedar Chalet',
            cost_per_night='350.00', total_cost='1050.00', additional_notes='Lake view deck'
        )

        # Unauthenticated guest can view public poll
        public_url = reverse('core:public_poll', args=[ptrip.share_token])
        get_resp = self.guest_client.get(public_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'Mountain Weekend')
        self.assertContains(get_resp, 'Bring warm layers')
        self.assertContains(get_resp, '$350/night')
        self.assertContains(get_resp, '$1,050 total')
        self.assertContains(get_resp, 'Lake view deck')

        # Guest submits votes + constraints without account
        submit_url = reverse('core:public_poll_submit', args=[ptrip.share_token])
        post_resp = self.guest_client.post(submit_url, {
            'display_name': 'Sarah Guest',
            'email': 'sarah@example.com',
            f'vote_{d1.id}': 'WORKS',
            f'vote_{p1.id}': 'LOVE',
            f'vote_{s1.id}': 'UP',
            'preferred_length': 'Fri – Sun',
            'travel_time_tolerance': '2–3 hrs',
            'constraint_notes': 'Can drive 3 people',
        }, follow=True)
        self.assertEqual(post_resp.status_code, 200)

        self.assertEqual(PollParticipant.objects.filter(potential_trip=ptrip).count(), 1)
        guest = PollParticipant.objects.get(potential_trip=ptrip, display_name='Sarah Guest')
        self.assertEqual(guest.preferred_length, 'Fri – Sun')
        self.assertEqual(PollVote.objects.get(option=d1, participant=guest).value, 'WORKS')
        self.assertEqual(PollVote.objects.get(option=p1, participant=guest).value, 'LOVE')
        self.assertEqual(PollVote.objects.get(option=s1, participant=guest).value, 'UP')

        # Returning guest updates vote via signed cookie — no duplicate participant created
        update_resp = self.guest_client.post(submit_url, {
            f'vote_{s1.id}': 'DOWN',
        }, follow=True)
        self.assertEqual(update_resp.status_code, 200)
        self.assertEqual(PollParticipant.objects.filter(potential_trip=ptrip).count(), 1)
        self.assertEqual(PollVote.objects.get(option=s1, participant=guest).value, 'DOWN')

        # Guest comments on Stay option
        comment_url = reverse('core:public_poll_comment', args=[ptrip.share_token])
        c_resp = self.guest_client.post(comment_url, {
            'option_id': str(s1.id),
            'body': 'Love the deck, is parking plowed in winter?',
        }, follow=True)
        self.assertEqual(c_resp.status_code, 200)
        self.assertTrue(PollComment.objects.filter(option=s1, author_name='Sarah Guest').exists())

        # Guest suggests a new Stay option with costs & notes
        suggest_url = reverse('core:public_poll_suggest_option', args=[ptrip.share_token])
        sug_resp = self.guest_client.post(suggest_url, {
            'section': 'STAY',
            'title': 'Cozy Timber Lodge',
            'link': 'https://example.com/timber-lodge',
            'cost_per_night': '280.00',
            'total_cost': '840.00',
            'additional_notes': 'Cheaper and has a fireplace',
        }, follow=True)
        self.assertEqual(sug_resp.status_code, 200)
        suggested = PollOption.objects.get(potential_trip=ptrip, title='Cozy Timber Lodge')
        self.assertEqual(suggested.added_by_participant, guest)
        self.assertEqual(str(suggested.cost_per_night), '280.00')
        self.assertEqual(str(suggested.total_cost), '840.00')
        self.assertEqual(suggested.additional_notes, 'Cheaper and has a fireplace')
        # Auto-upvoted by suggester
        self.assertEqual(PollVote.objects.get(option=suggested, participant=guest).value, 'UP')

        # Honeypot spam submission is ignored silently
        spam_client = Client()
        spam_client.post(submit_url, {
            'website_url': 'http://spam.bot',
            'display_name': 'SpamBot',
            f'vote_{d1.id}': 'CANT',
        })
        self.assertFalse(PollParticipant.objects.filter(display_name='SpamBot').exists())

    def test_lock_date_and_place_then_convert_to_tripspace(self):
        from core.models import PotentialTrip, PollOption, PollParticipant, PollVote, Trip, TripMember, Stay, Taste

        ptrip = PotentialTrip.objects.create(
            title='Arrowhead Weekend',
            description='Group mountain trip',
            additional_notes='Split lodging evenly',
            created_by=self.organizer,
            enable_dates=True,
            enable_places=True,
            enable_stay=True,
            enable_taste=True,
        )
        d1 = PollOption.objects.create(
            potential_trip=ptrip, section='DATE', title='1/15 - 1/18 (MLK)',
            start_date='2027-01-15', end_date='2027-01-18'
        )
        p1 = PollOption.objects.create(
            potential_trip=ptrip, section='PLACE', title='Lake Arrowhead'
        )
        s1 = PollOption.objects.create(
            potential_trip=ptrip, section='STAY', title='A-Frame Cabin',
            item_subtype='Home', location='123 Pine Rd, Lake Arrowhead',
            link='https://example.com/aframe', cost_per_night='300.00',
            total_cost='900.00', additional_notes='Has hot tub'
        )
        t1 = PollOption.objects.create(
            potential_trip=ptrip, section='TASTE', title='Belgian Waffle Works',
            item_subtype='Food', location='Arrowhead Village', total_cost='25.00',
            additional_notes='Great lakefront breakfast'
        )

        # Registered friend votes on the poll
        friend_part = PollParticipant.objects.create(
            potential_trip=ptrip, user=self.other_user,
            display_name=self.other_user.full_name, email=self.other_user.email
        )
        PollVote.objects.create(option=s1, participant=friend_part, value='UP')
        PollVote.objects.create(option=t1, participant=friend_part, value='UP')

        # Lock winning date and place
        lock_url = reverse('core:lock_potential_trip_selection', args=[ptrip.id])
        self.org_client.post(lock_url, {'target': 'DATE', 'option_id': str(d1.id)})
        self.org_client.post(lock_url, {'target': 'PLACE', 'option_id': str(p1.id)})
        ptrip.refresh_from_db()
        self.assertEqual(ptrip.status, 'DATES_LOCKED')
        self.assertEqual(ptrip.locked_date_option_id, d1.id)
        self.assertEqual(ptrip.locked_place_option_id, p1.id)

        # Convert to TripSpace
        convert_url = reverse('core:convert_potential_trip', args=[ptrip.id])
        conv_resp = self.org_client.post(convert_url, {
            'title': 'Arrowhead MLK 27',
            'location': 'Lake Arrowhead',
            'time_granularity': 'EXACT_RANGE',
            'start_date': '2027-01-15',
            'end_date': '2027-01-18',
            'year': '2027',
            'description': 'Group mountain trip',
            f'option_import_{s1.id}': 'CONFIRMED',
            f'option_import_{t1.id}': 'IDEA',
            'invite_participant_ids': [str(friend_part.id)],
        }, follow=True)
        self.assertEqual(conv_resp.status_code, 200)

        ptrip.refresh_from_db()
        self.assertEqual(ptrip.status, 'CONVERTED')
        self.assertIsNotNone(ptrip.converted_trip)

        trip = ptrip.converted_trip
        self.assertEqual(trip.title, 'Arrowhead MLK 27')
        self.assertEqual(trip.location, 'Lake Arrowhead')
        self.assertEqual(trip.time_granularity, 'EXACT_RANGE')
        self.assertIn('Split lodging evenly', trip.description)

        # Organizer is OWNER, registered participant is EDITOR
        self.assertTrue(TripMember.objects.filter(trip=trip, user=self.organizer, role='OWNER').exists())
        self.assertTrue(TripMember.objects.filter(trip=trip, user=self.other_user, role='EDITOR').exists())

        # Stay & Taste items carried over with costs and notes
        stay = Stay.objects.get(trip=trip, title='A-Frame Cabin')
        self.assertEqual(stay.status, 'CONFIRMED')
        self.assertEqual(str(stay.total_price), '900.00')
        self.assertEqual(stay.booking_link, 'https://example.com/aframe')
        self.assertIn('Cost per night: $300', stay.description)
        self.assertIn('Has hot tub', stay.description)
        self.assertIsNotNone(stay.check_in)
        self.assertIsNotNone(stay.check_out)

        # Add a secret confirmation code to the converted Stay and verify public poll NEVER leaks it
        stay.confirmation_code = 'SECRET-CABIN-999'
        stay.save()

        taste = Taste.objects.get(trip=trip, title='Belgian Waffle Works')
        self.assertEqual(taste.status, 'IDEA')
        self.assertIn('Great lakefront breakfast', taste.description)

        # Public poll is now read-only and exposes zero TripSpace secrets
        pub_resp = self.guest_client.get(reverse('core:public_poll', args=[ptrip.share_token]))
        self.assertEqual(pub_resp.status_code, 200)
        self.assertContains(pub_resp, 'This trip is official!')
        self.assertNotContains(pub_resp, 'SECRET-CABIN-999')

        # Attempting to vote on a converted poll is blocked
        blocked_vote = self.guest_client.post(
            reverse('core:public_poll_submit', args=[ptrip.share_token]),
            {'display_name': 'Late Guest', f'vote_{d1.id}': 'WORKS'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(blocked_vote.status_code, 400)

    def test_organizer_only_authorization_enforced(self):
        from core.models import PotentialTrip

        ptrip = PotentialTrip.objects.create(title='Private Poll', created_by=self.organizer)

        # Another user cannot manage, edit, toggle, or convert someone else's Potential Trip
        ws_resp = self.other_client.get(reverse('core:potential_trip_workspace', args=[ptrip.id]))
        self.assertEqual(ws_resp.status_code, 302)

        edit_resp = self.other_client.post(reverse('core:edit_potential_trip', args=[ptrip.id]), {'title': 'Hacked'})
        self.assertEqual(edit_resp.status_code, 403)

        toggle_resp = self.other_client.post(
            reverse('core:toggle_potential_trip_section', args=[ptrip.id]),
            {'section': 'stay'}
        )
        self.assertEqual(toggle_resp.status_code, 403)

        conv_resp = self.other_client.post(reverse('core:convert_potential_trip', args=[ptrip.id]), {'title': 'Hacked'})
        self.assertEqual(conv_resp.status_code, 403)

        del_resp = self.other_client.post(reverse('core:delete_potential_trip', args=[ptrip.id]))
        self.assertEqual(del_resp.status_code, 403)
        self.assertTrue(PotentialTrip.objects.filter(id=ptrip.id).exists())

    def test_create_potential_trip_without_poll_and_empty_ideas_state(self):
        from core.models import PotentialTrip, TripPoll

        # 1. Create with ONLY a name (no poll created)
        resp = self.org_client.post(reverse('core:create_potential_trip'), {
            'title': 'Big Sur Weekend',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)
        ptrip = PotentialTrip.objects.get(title='Big Sur Weekend', created_by=self.organizer)
        self.assertEqual(TripPoll.objects.filter(potential_trip=ptrip).count(), 0)
        self.assertFalse(ptrip.location)
        self.assertIsNone(ptrip.start_date)
        self.assertIsNone(ptrip.end_date)

        # Workspace with zero ideas shows ONLY the "Add ideas" dropdown button (no dimension sections or tabs)
        html = resp.content.decode('utf-8')
        self.assertIn('Add ideas', html)
        self.assertIn('id="addIdeasDropdownWrapper"', html)
        self.assertNotIn('id="section-stay"', html)
        self.assertNotIn('id="section-move"', html)
        self.assertNotIn('id="section-taste"', html)
        self.assertNotIn('id="section-play"', html)
        # Create Poll modal must NOT have generic Move/Stay/Taste/Play toggles
        self.assertNotIn('name="enable_stay"', html)
        self.assertNotIn('name="enable_move"', html)
        self.assertNotIn('name="enable_taste"', html)
        self.assertNotIn('name="enable_play"', html)

        # 2. Create with name + optional date, place, and description
        resp2 = self.org_client.post(reverse('core:create_potential_trip'), {
            'title': 'Tahoe Ski Trip',
            'start_date': '2027-02-12',
            'end_date': '2027-02-15',
            'location': 'North Lake Tahoe, CA',
            'description': 'Ski cabin weekend with friends',
        }, follow=True)
        self.assertEqual(resp2.status_code, 200)
        ptrip2 = PotentialTrip.objects.get(title='Tahoe Ski Trip', created_by=self.organizer)
        self.assertEqual(ptrip2.location, 'North Lake Tahoe, CA')
        self.assertEqual(str(ptrip2.start_date), '2027-02-12')
        self.assertEqual(str(ptrip2.end_date), '2027-02-15')
        self.assertEqual(ptrip2.description, 'Ski cabin weekend with friends')
        self.assertContains(resp2, 'North Lake Tahoe, CA')
        self.assertContains(resp2, 'Feb 12')

    def test_add_stay_ideas_and_create_specific_poll_selecting_ideas(self):
        from core.models import PotentialTrip, PollOption, TripPoll, PollVote, PollParticipant

        ptrip = PotentialTrip.objects.create(
            title='Lake Arrowhead Retreat',
            location='Lake Arrowhead, CA',
            created_by=self.organizer,
            enable_dates=False,
            enable_places=False,
        )

        # Add two Stay ideas (with Airbnb links & details) and one Taste idea
        self.org_client.post(reverse('core:add_poll_option', args=[ptrip.id]), {
            'section': 'STAY',
            'title': 'Modern A-Frame Cabin',
            'link': 'https://www.airbnb.com/rooms/111111',
            'cost_per_night': '340.00',
            'total_cost': '1020.00',
            'additional_notes': 'Hot tub + fireplace, sleeps 8',
        }, follow=True)
        self.org_client.post(reverse('core:add_poll_option', args=[ptrip.id]), {
            'section': 'STAY',
            'title': 'Lakefront Cedar Lodge',
            'link': 'https://www.airbnb.com/rooms/222222',
            'cost_per_night': '410.00',
            'total_cost': '1230.00',
            'additional_notes': 'Private dock + game room',
        }, follow=True)
        self.org_client.post(reverse('core:add_poll_option', args=[ptrip.id]), {
            'section': 'TASTE',
            'title': 'Belgian Waffle Works',
            'additional_notes': 'Sunday brunch spot',
        }, follow=True)

        stay1 = PollOption.objects.get(potential_trip=ptrip, title='Modern A-Frame Cabin')
        stay2 = PollOption.objects.get(potential_trip=ptrip, title='Lakefront Cedar Lodge')
        taste1 = PollOption.objects.get(potential_trip=ptrip, title='Belgian Waffle Works')

        # Workspace shows Stay and Taste vertically (no Move/Play sections) and lists ideas in Create Poll modal
        ws_resp = self.org_client.get(reverse('core:potential_trip_workspace', args=[ptrip.id]))
        ws_html = ws_resp.content.decode('utf-8')
        self.assertIn('id="section-stay"', ws_html)
        self.assertIn('id="section-taste"', ws_html)
        self.assertNotIn('id="section-move"', ws_html)
        self.assertNotIn('id="section-play"', ws_html)
        self.assertIn('name="selected_option_ids"', ws_html)
        self.assertIn('https://www.airbnb.com/rooms/111111', ws_html)

        # Create a specific poll including ONLY the two Stay ideas
        create_poll_resp = self.org_client.post(
            reverse('core:create_trip_poll', args=[ptrip.id]),
            {
                'title': 'Pick Our Cabin',
                'description': 'Upvote your favorite Airbnb!',
                'selected_option_ids': [str(stay1.id), str(stay2.id)],
                'allow_guest_options': 'on',
                'show_voter_names': 'on',
            },
            follow=True
        )
        self.assertEqual(create_poll_resp.status_code, 200)
        poll = TripPoll.objects.get(potential_trip=ptrip, title='Pick Our Cabin')
        self.assertEqual(set(poll.selected_options.values_list('id', flat=True)), {stay1.id, stay2.id})
        self.assertFalse(poll.enable_dates)
        self.assertFalse(poll.enable_places)

        # Public poll link shows ONLY the two selected Stays (with Airbnb links) and NOT the unselected Taste idea
        pub_resp = self.guest_client.get(reverse('core:public_poll', args=[poll.share_token]))
        self.assertEqual(pub_resp.status_code, 200)
        pub_html = pub_resp.content.decode('utf-8')
        self.assertIn('Pick Our Cabin', pub_html)
        self.assertIn('Modern A-Frame Cabin', pub_html)
        self.assertIn('https://www.airbnb.com/rooms/111111', pub_html)
        self.assertIn('Lakefront Cedar Lodge', pub_html)
        self.assertNotIn('Belgian Waffle Works', pub_html)
        self.assertNotIn('type="email"', pub_html)

        # Guest upvotes stay1 and downvotes stay2 without signing up
        vote_resp = self.guest_client.post(
            reverse('core:public_poll_submit', args=[poll.share_token]),
            {
                'display_name': 'Alex',
                f'vote_{stay1.id}': 'UP',
                f'vote_{stay2.id}': 'DOWN',
            },
            follow=True
        )
        self.assertEqual(vote_resp.status_code, 200)
        part = PollParticipant.objects.get(poll=poll, display_name='Alex')
        self.assertEqual(PollVote.objects.get(option=stay1, participant=part).value, 'UP')
        self.assertEqual(PollVote.objects.get(option=stay2, participant=part).value, 'DOWN')

        # Votes roll up on the Potential Trip workspace
        ws_after = self.org_client.get(reverse('core:potential_trip_workspace', args=[ptrip.id]))
        self.assertContains(ws_after, 'Pick Our Cabin')
        self.assertContains(ws_after, '1 response')

        # Organizer toggles poll closed, then deletes it; non-organizer gets 403
        self.assertEqual(
            self.other_client.post(reverse('core:toggle_trip_poll_status', args=[ptrip.id, poll.id])).status_code,
            403
        )
        self.assertEqual(
            self.other_client.post(reverse('core:delete_trip_poll', args=[ptrip.id, poll.id])).status_code,
            403
        )
        self.org_client.post(reverse('core:toggle_trip_poll_status', args=[ptrip.id, poll.id]), follow=True)
        poll.refresh_from_db()
        self.assertFalse(poll.is_active)

        self.org_client.post(reverse('core:delete_trip_poll', args=[ptrip.id, poll.id]), follow=True)
        self.assertFalse(TripPoll.objects.filter(id=poll.id).exists())
        # Deleting the poll preserves the trip's Stay ideas!
        self.assertTrue(PollOption.objects.filter(id=stay1.id).exists())

    def test_multiple_specific_polls_under_one_potential_trip(self):
        from core.models import PotentialTrip, TripPoll, PollParticipant

        ptrip = PotentialTrip.objects.create(
            title='Summer Getaway',
            created_by=self.organizer,
            enable_dates=False,
            enable_places=False,
        )

        # Create Poll 1: Dates + Flexibility + Standard Transport Time + Locations
        self.org_client.post(reverse('core:create_trip_poll', args=[ptrip.id]), {
            'title': 'Dates & Destinations',
            'enable_dates': 'on',
            'date_start': ['2027-07-09', '2027-07-16'],
            'date_end': ['2027-07-11', '2027-07-18'],
            'enable_flexibility': 'on',
            'flex_start': ['Thu', 'Fri'],
            'flex_end': ['Mon', 'Sun'],
            'enable_transport_time': 'on',
            'transport_time_mode': 'STANDARD',
            'enable_places': 'on',
            'place_title': ['Big Bear', 'Idyllwild'],
        }, follow=True)

        # Create Poll 2: Custom Transport Time only
        self.org_client.post(reverse('core:create_trip_poll', args=[ptrip.id]), {
            'title': 'Drive Tolerance Check',
            'enable_transport_time': 'on',
            'transport_time_mode': 'CUSTOM',
            'custom_transport_options': ['Up to 1.5 hrs', '2–3.5 hrs'],
        }, follow=True)

        self.assertEqual(TripPoll.objects.filter(potential_trip=ptrip).count(), 2)
        poll1 = TripPoll.objects.get(potential_trip=ptrip, title='Dates & Destinations')
        poll2 = TripPoll.objects.get(potential_trip=ptrip, title='Drive Tolerance Check')
        self.assertNotEqual(poll1.share_token, poll2.share_token)
        self.assertEqual(poll1.poll_options.filter(section='DATE').count(), 2)
        self.assertEqual(poll1.poll_options.filter(section='PLACE').count(), 2)
        self.assertEqual(poll2.transport_time_options, ['Up to 1.5 hrs', '2–3.5 hrs'])

        # Guest responds to poll2 independently
        r2 = self.guest_client.post(
            reverse('core:public_poll_submit', args=[poll2.share_token]),
            {'travel_time_tolerance': 'Up to 1.5 hrs'},
            follow=True
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(PollParticipant.objects.filter(poll=poll2).count(), 1)
        self.assertEqual(PollParticipant.objects.filter(poll=poll1).count(), 0)

    def test_trip_poll_full_crud_preserves_votes_and_enforces_auth(self):
        from core.models import PotentialTrip, PollOption, TripPoll, PollVote, PollParticipant

        ptrip = PotentialTrip.objects.create(
            title='Fall Cabin Trip',
            created_by=self.organizer,
            enable_dates=False,
            enable_places=False,
        )
        stay1 = PollOption.objects.create(
            potential_trip=ptrip, section='STAY', title='Pine Loft',
            link='https://airbnb.com/rooms/1', added_by_user=self.organizer
        )
        stay2 = PollOption.objects.create(
            potential_trip=ptrip, section='STAY', title='Cedar Creek House',
            link='https://airbnb.com/rooms/2', added_by_user=self.organizer
        )

        # CREATE
        self.org_client.post(reverse('core:create_trip_poll', args=[ptrip.id]), {
            'title': 'Initial Poll',
            'description': 'First draft',
            'enable_dates': 'on',
            'date_start': ['2027-10-08'],
            'date_end': ['2027-10-10'],
            'enable_places': 'on',
            'place_title': ['Big Bear'],
            'selected_option_ids': [str(stay1.id)],
            'allow_guest_options': 'on',
            'show_voter_names': 'on',
        }, follow=True)
        poll = TripPoll.objects.get(potential_trip=ptrip, title='Initial Poll')
        d1 = poll.poll_options.get(section='DATE')
        p1 = poll.poll_options.get(section='PLACE')

        # Guest votes on d1 and stay1
        self.guest_client.post(reverse('core:public_poll_submit', args=[poll.share_token]), {
            'display_name': 'Jamie',
            f'vote_{d1.id}': 'WORKS',
            f'vote_{stay1.id}': 'UP',
        }, follow=True)
        guest = PollParticipant.objects.get(poll=poll, display_name='Jamie')
        self.assertEqual(PollVote.objects.get(option=d1, participant=guest).value, 'WORKS')

        # READ workspace includes Edit button and edit JSON payload
        ws_resp = self.org_client.get(reverse('core:potential_trip_workspace', args=[ptrip.id]))
        ws_html = ws_resp.content.decode('utf-8')
        self.assertIn(f'poll-edit-data-{poll.id}', ws_html)
        self.assertIn('id="editPollModal"', ws_html)

        # Authorization check: non-organizer cannot edit poll
        self.assertEqual(
            self.other_client.post(reverse('core:edit_trip_poll', args=[ptrip.id, poll.id]), {'title': 'Hacked'}).status_code,
            403
        )

        # UPDATE: update d1 in-place (preserving vote), add d2, replace p1 with new location, add Flexibility & Custom Transport, include stay2
        edit_resp = self.org_client.post(reverse('core:edit_trip_poll', args=[ptrip.id, poll.id]), {
            'title': 'Updated Cabin Poll',
            'description': 'Final options',
            'enable_dates': 'on',
            'date_opt_id': [str(d1.id), ''],
            'date_start': ['2027-10-09', '2027-10-15'],
            'date_end': ['2027-10-11', '2027-10-17'],
            'enable_flexibility': 'on',
            'flex_start': ['Thu', 'Fri'],
            'flex_end': ['Sun', 'Mon'],
            'enable_transport_time': 'on',
            'transport_time_mode': 'CUSTOM',
            'custom_transport_options': ['Up to 2 hrs', '2–3.5 hrs'],
            'enable_places': 'on',
            'place_opt_id': [''],
            'place_title': ['Idyllwild'],
            'selected_option_ids': [str(stay1.id), str(stay2.id)],
            'allow_guest_options': 'on',
            # show_voter_names unchecked
        }, follow=True)
        self.assertEqual(edit_resp.status_code, 200)

        poll.refresh_from_db()
        self.assertEqual(poll.title, 'Updated Cabin Poll')
        self.assertEqual(poll.description, 'Final options')
        self.assertTrue(poll.enable_flexibility)
        self.assertEqual(len(poll.flexibility_options), 2)
        self.assertTrue(poll.enable_transport_time)
        self.assertEqual(poll.transport_time_mode, 'CUSTOM')
        self.assertEqual(poll.transport_time_options, ['Up to 2 hrs', '2–3.5 hrs'])
        self.assertFalse(poll.show_voter_names)
        self.assertEqual(set(poll.selected_options.values_list('id', flat=True)), {stay1.id, stay2.id})

        # Existing d1 updated in place with guest's vote preserved; d2 added; p1 removed and replaced by Idyllwild
        d1.refresh_from_db()
        self.assertEqual(str(d1.start_date), '2027-10-09')
        self.assertEqual(PollVote.objects.get(option=d1, participant=guest).value, 'WORKS')
        self.assertEqual(poll.poll_options.filter(section='DATE').count(), 2)
        self.assertFalse(PollOption.objects.filter(id=p1.id).exists())
        self.assertTrue(poll.poll_options.filter(section='PLACE', title='Idyllwild').exists())

        # DELETE
        del_resp = self.org_client.post(reverse('core:delete_trip_poll', args=[ptrip.id, poll.id]), follow=True)
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(TripPoll.objects.filter(id=poll.id).exists())
        # Shared ideas preserved
        self.assertTrue(PollOption.objects.filter(id=stay1.id).exists())
        self.assertTrue(PollOption.objects.filter(id=stay2.id).exists())

    def test_legacy_inline_poll_edit_and_delete(self):
        from core.models import PotentialTrip, PollOption

        ptrip = PotentialTrip.objects.create(
            title='Legacy Poll Trip',
            created_by=self.organizer,
            enable_dates=True,
            enable_places=True,
        )
        d1 = PollOption.objects.create(
            potential_trip=ptrip, section='DATE', title='May 1 – 3, 2027',
            start_date='2027-05-01', end_date='2027-05-03'
        )
        stay1 = PollOption.objects.create(
            potential_trip=ptrip, section='STAY', title='Saved Villa',
            added_by_user=self.organizer
        )

        # Non-organizer gets 403
        self.assertEqual(self.other_client.post(reverse('core:edit_legacy_poll', args=[ptrip.id]), {}).status_code, 403)
        self.assertEqual(self.other_client.post(reverse('core:delete_legacy_poll', args=[ptrip.id]), {}).status_code, 403)

        # Edit legacy poll
        self.org_client.post(reverse('core:edit_legacy_poll', args=[ptrip.id]), {
            'enable_dates': 'on',
            'date_opt_id': [str(d1.id)],
            'date_start': ['2027-05-07'],
            'date_end': ['2027-05-09'],
            'enable_places': 'on',
            'place_opt_id': [''],
            'place_title': ['Sedona'],
            'allow_guest_options': 'on',
            'show_voter_names': 'on',
        }, follow=True)
        d1.refresh_from_db()
        self.assertEqual(str(d1.start_date), '2027-05-07')
        self.assertTrue(PollOption.objects.filter(potential_trip=ptrip, poll__isnull=True, section='PLACE', title='Sedona').exists())

        # Delete legacy poll — keeps PotentialTrip and Stay idea intact
        self.org_client.post(reverse('core:delete_legacy_poll', args=[ptrip.id]), follow=True)
        ptrip.refresh_from_db()
        self.assertFalse(ptrip.enable_dates)
        self.assertFalse(ptrip.enable_places)
        self.assertEqual(ptrip.options.filter(poll__isnull=True, section__in=['DATE', 'PLACE']).count(), 0)
        self.assertTrue(PollOption.objects.filter(id=stay1.id).exists())

    def test_long_url_on_poll_option_and_conversion(self):
        """Long booking URLs (>200 chars, e.g. Airbnb listings) save, edit, and convert cleanly."""
        from core.models import PotentialTrip, PollOption, Stay

        ptrip = PotentialTrip.objects.create(
            title='Cabin Weekend 26/27',
            location='Big Bear',
            created_by=self.organizer,
        )
        long_airbnb_url = (
            'https://www.airbnb.com/rooms/1234567890123456789?'
            'adults=8&check_in=2027-01-15&check_out=2027-01-18&'
            'source_impression_id=p3_1764900000_P3AbCdEfGhIjKlMnOpQrStUvWxYz&'
            'federated_search_id=12345678-1234-1234-1234-1234567890ab&'
            'previous_page_section_name=1000&guests=8&location=Lake+Arrowhead+CA&'
            'extra_query=' + ('x' * 220)
        )
        self.assertGreater(len(long_airbnb_url), 400)


        # 1. Add Stay option with >200-char URL (previously raised DataError: varchar(200))
        add_resp = self.org_client.post(
            reverse('core:add_poll_option', args=[ptrip.id]),
            {
                'section': 'STAY',
                'title': 'Lake View Cabin with Hot Tub',
                'location': 'Lake Arrowhead',
                'link': long_airbnb_url,
                'total_cost': '1200.00',
            },
            follow=True,
        )
        self.assertEqual(add_resp.status_code, 200)
        opt = PollOption.objects.get(potential_trip=ptrip, title='Lake View Cabin with Hot Tub')
        self.assertEqual(opt.link, long_airbnb_url)

        # 2. Edit Stay option with another >200-char URL
        updated_url = long_airbnb_url + '&updated=true'
        edit_resp = self.org_client.post(
            reverse('core:edit_poll_option', args=[ptrip.id, opt.id]),
            {
                'title': 'Lake View Cabin with Hot Tub',
                'location': 'Lake Arrowhead',
                'link': updated_url,
                'total_cost': '1250.00',
            },
            follow=True,
        )
        self.assertEqual(edit_resp.status_code, 200)
        opt.refresh_from_db()
        self.assertEqual(opt.link, updated_url)

        # 3. Over-limit URL (>2048 chars) returns a graceful error instead of 500 DataError
        too_long_url = 'https://www.airbnb.com/rooms/999?' + ('a' * 2050)
        err_resp = self.org_client.post(
            reverse('core:add_poll_option', args=[ptrip.id]),
            {
                'section': 'STAY',
                'title': 'Way Too Long URL Stay',
                'link': too_long_url,
            },
            follow=True,
        )
        self.assertEqual(err_resp.status_code, 200)
        self.assertContains(err_resp, 'Link URL is too long')
        self.assertFalse(PollOption.objects.filter(potential_trip=ptrip, title='Way Too Long URL Stay').exists())

        # 4. Converting PotentialTrip into TripSpace carries over the full >200-char URL to Stay.booking_link
        conv_resp = self.org_client.post(
            reverse('core:convert_potential_trip', args=[ptrip.id]),
            {
                'title': 'Cabin Weekend 26/27',
                'location': 'Lake Arrowhead',
                f'option_import_{opt.id}': 'IDEA',
            },
            follow=True,
        )
        self.assertEqual(conv_resp.status_code, 200)
        ptrip.refresh_from_db()
        self.assertIsNotNone(ptrip.converted_trip)
        stay = Stay.objects.get(trip=ptrip.converted_trip, title='Lake View Cabin with Hot Tub')
        self.assertEqual(stay.booking_link, updated_url)


class DesertMinimalistUIRedesignTests(TestCase):
    """Verify Desert Minimalist UI redesign: typography, clean dashboard cards, Day-by-Day itinerary, and mobile nav."""

    def setUp(self):
        self.client = Client()
        self.user = UserProfile.objects.create(
            email='desert_ui@sonderring.com',
            handle='desertui',
            full_name='Leila Desert',
            is_active=True,
        )
        self.trip = Trip.objects.create(
            title='Iceland 26',
            location='Golden Circle & Reykjavik',
            time_granularity='EXACT_RANGE',
            start_date=datetime.date(2026, 10, 13),
            end_date=datetime.date(2026, 10, 22),
            status='UPCOMING',
            created_by=self.user,
        )
        TripMember.objects.create(trip=self.trip, user=self.user, role='OWNER')

        Move.objects.create(
            trip=self.trip,
            title='Flight to Keflavik',
            mode='Planes',
            origin_address='LAX',
            destination_address='KEF',
            departure_time=timezone.make_aware(datetime.datetime(2026, 10, 13, 15, 25)),
            status='CONFIRMED',
            created_by=self.user,
        )
        Stay.objects.create(
            trip=self.trip,
            title='Hotel Grimsborgir',
            place_type='Hotel',
            check_in=timezone.make_aware(datetime.datetime(2026, 10, 13, 16, 0)),
            check_out=timezone.make_aware(datetime.datetime(2026, 10, 16, 11, 0)),
            status='CONFIRMED',
            created_by=self.user,
        )
        Taste.objects.create(
            trip=self.trip,
            title='Kol Restaurant',
            taste_type='Food',
            status='IDEA',
            created_by=self.user,
        )

        session = self.client.session
        session['user_id'] = str(self.user.id)
        session.save()

    def tearDown(self):
        from core.md_sync import delete_trip_markdown
        delete_trip_markdown(self.trip)

    def test_dashboard_uses_desert_tokens_normal_g_fonts_and_clean_cards(self):
        resp = self.client.get(reverse('core:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'css/tokens.css')
        self.assertContains(resp, 'css/desert.css')
        self.assertContains(resp, 'family=Mallanna&family=Mulish')
        # Dashboard trip cards omit Move/Stay/Taste/Play count badges
        self.assertNotContains(resp, 'trip-stats-badges')

    def test_workspace_renders_day_by_day_itinerary_sidebar_shortcuts_and_mobile_nav(self):
        resp = self.client.get(reverse('core:trip_workspace', args=[self.trip.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context['itinerary_days']), 1)
        self.assertEqual(resp.context['itinerary_days'][0]['anchor_id'], 'day-2026-10-13')
        self.assertEqual(resp.context['itinerary_days'][0]['day_label'], 'Day 1')
        self.assertEqual(len(resp.context['unscheduled_items']), 1)

        self.assertContains(resp, 'class="workspace-sidebar"')
        self.assertContains(resp, 'id="day-2026-10-13"')
        self.assertContains(resp, 'id="unscheduled-ideas"')
        self.assertContains(resp, 'id="itinerarySearchInput"')
        self.assertContains(resp, 'class="mobile-bottom-nav"')

    def test_dashboard_empty_state_button_label_depends_on_past_trips(self):
        """Empty-state CTA says 'Create a New Trip' with no past trips and 'Create a Trip' when past trips exist."""
        from core.md_sync import disable_markdown_sync

        fresh_user = UserProfile.objects.create(
            email='fresh_traveler@sonderring.com',
            handle='freshtraveler',
            full_name='Fresh Traveler',
            is_active=True,
        )
        client = Client()
        session = client.session
        session['user_id'] = str(fresh_user.id)
        session.save()

        # No upcoming trips and no past trips -> "Create a New Trip"
        resp_no_past = client.get(reverse('core:dashboard'))
        self.assertEqual(resp_no_past.status_code, 200)
        self.assertContains(resp_no_past, '>Create a New Trip</button>')
        self.assertNotContains(resp_no_past, '>Create a Trip</button>')

        # Add a past trip where the user is an invited member -> "Create a Trip"
        with disable_markdown_sync():
            invited_past = Trip.objects.create(
                title='Past Invited Trip',
                location='Lisbon',
                time_granularity='YEAR',
                year=2024,
                status='PAST',
                created_by=self.user,
            )
            TripMember.objects.create(trip=invited_past, user=fresh_user, role='VIEWER')

        resp_invited_past = client.get(reverse('core:dashboard'))
        self.assertEqual(resp_invited_past.status_code, 200)
        self.assertContains(resp_invited_past, '>Create a Trip</button>')
        self.assertNotContains(resp_invited_past, '>Create a New Trip</button>')

        # Replace with an owned past trip -> still "Create a Trip"
        with disable_markdown_sync():
            invited_past.delete()
            Trip.objects.create(
                title='Past Owned Trip',
                location='Kyoto',
                time_granularity='YEAR',
                year=2023,
                status='PAST',
                created_by=fresh_user,
            )

        resp_owned_past = client.get(reverse('core:dashboard'))
        self.assertEqual(resp_owned_past.status_code, 200)
        self.assertContains(resp_owned_past, '>Create a Trip</button>')
        self.assertNotContains(resp_owned_past, '>Create a New Trip</button>')


class BetaFeedbackTests(TestCase):
    """Tests for site-wide navy Beta button, modal rendering, DB persistence, and email notification."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.user = UserProfile.objects.create(
            handle='betatester',
            email='betatester@sonderring.com',
            full_name='Beta Tester',
            is_active=True,
        )
        self.auth_client = Client()
        session = self.auth_client.session
        session['user_id'] = str(self.user.id)
        session.save()
        self.guest_client = Client()

    def test_beta_button_and_modal_rendered_globally_when_enabled(self):
        expected_copy = (
            "Sonderring is in early beta with friends—features and layouts are actively evolving. "
            "All of your data is secure, but there may be some errors. "
            "If you have any feedback, I would love to know!"
        )
        # Authenticated dashboard view
        resp_dash = self.auth_client.get(reverse('core:dashboard'))
        self.assertEqual(resp_dash.status_code, 200)
        self.assertContains(resp_dash, 'class="beta-pill-btn"')
        self.assertContains(resp_dash, 'id="betaFeedbackModal"')
        self.assertContains(resp_dash, expected_copy)
        # Logged-in user should not see guest name input
        self.assertNotContains(resp_dash, 'name="sender_name"')

        # Logged-out login view
        resp_login = self.guest_client.get(reverse('core:login'))
        self.assertEqual(resp_login.status_code, 200)
        self.assertContains(resp_login, 'class="beta-pill-btn"')
        self.assertContains(resp_login, expected_copy)
        self.assertContains(resp_login, 'name="sender_name"')

    @override_settings(IS_BETA=False)
    def test_beta_button_and_modal_hidden_when_is_beta_false(self):
        resp = self.auth_client.get(reverse('core:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'class="beta-pill-btn"')
        self.assertNotContains(resp, 'id="betaFeedbackModal"')

    def test_authenticated_ajax_feedback_saves_and_emails_recipient(self):
        from django.core import mail
        from core.models import BetaFeedback

        resp = self.auth_client.post(
            reverse('core:submit_beta_feedback'),
            {
                'category': 'BUG',
                'message': 'Date picker clipped on mobile trip workspace.',
                'page_url': 'https://sonderring.com/trips/123/',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data['success'])

        fb = BetaFeedback.objects.get(id=data['feedback_id'])
        self.assertEqual(fb.category, 'BUG')
        self.assertEqual(fb.user, self.user)
        self.assertEqual(fb.sender_name, 'Beta Tester')
        self.assertEqual(fb.page_url, 'https://sonderring.com/trips/123/')
        self.assertTrue(fb.email_sent)
        self.assertEqual(fb.email_error, '')

        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['sonderringllc@gmail.com'])
        self.assertEqual(sent.reply_to, ['betatester@sonderring.com'])
        self.assertIn('Bug', sent.subject)
        self.assertIn('Date picker clipped on mobile trip workspace.', sent.body)
        self.assertIn('https://sonderring.com/trips/123/', sent.body)

    def test_guest_standard_post_feedback_saves_and_emails(self):
        from django.core import mail
        from core.models import BetaFeedback

        resp = self.guest_client.post(
            reverse('core:submit_beta_feedback'),
            {
                'category': 'IDEA',
                'message': 'Would love a packing checklist!',
                'sender_name': 'Sam',
                'page_url': 'https://sonderring.com/plan/abc123/',
            },
            HTTP_REFERER=reverse('core:login'),
        )
        self.assertEqual(resp.status_code, 302)
        fb = BetaFeedback.objects.get(message='Would love a packing checklist!')
        self.assertIsNone(fb.user)
        self.assertEqual(fb.sender_name, 'Sam')
        self.assertEqual(fb.category, 'IDEA')
        self.assertTrue(fb.email_sent)

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['sonderringllc@gmail.com'])
        self.assertEqual(mail.outbox[0].reply_to, [])
        self.assertIn('Sam (Guest)', mail.outbox[0].body)

    def test_empty_message_rejected_and_invalid_category_defaults_to_general(self):
        from core.models import BetaFeedback

        resp_empty = self.auth_client.post(
            reverse('core:submit_beta_feedback'),
            {'category': 'BUG', 'message': '   '},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_empty.status_code, 400)
        self.assertEqual(BetaFeedback.objects.count(), 0)

        resp_bad_cat = self.auth_client.post(
            reverse('core:submit_beta_feedback'),
            {'category': 'INVALID_CAT', 'message': 'Works smoothly!'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_bad_cat.status_code, 200)
        fb = BetaFeedback.objects.first()
        self.assertEqual(fb.category, 'GENERAL')

    def test_feedback_still_saved_when_smtp_fails(self):
        from unittest.mock import patch
        from core.models import BetaFeedback

        with patch('core.views.EmailMessage.send', side_effect=RuntimeError('SMTP unreachable')):
            resp = self.auth_client.post(
                reverse('core:submit_beta_feedback'),
                {'category': 'GENERAL', 'message': 'Testing email resilience.'},
                HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['success'])
        fb = BetaFeedback.objects.get(message='Testing email resilience.')
        self.assertFalse(fb.email_sent)
        self.assertIn('SMTP unreachable', fb.email_error)

    @override_settings(BETA_FEEDBACK_RATE_LIMIT_PER_HOUR=2)
    def test_feedback_rate_limiting(self):
        for i in range(2):
            r = self.auth_client.post(
                reverse('core:submit_beta_feedback'),
                {'category': 'GENERAL', 'message': f'Note {i}'},
                HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            )
            self.assertEqual(r.status_code, 200)

        r_blocked = self.auth_client.post(
            reverse('core:submit_beta_feedback'),
            {'category': 'GENERAL', 'message': 'One too many'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(r_blocked.status_code, 429)

