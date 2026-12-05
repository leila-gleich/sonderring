from django.urls import path
from . import views
from . import potential_views

app_name = 'core'

urlpatterns = [
    # Auth & Profiles
    path('login/', views.login_view, name='login'),
    path('signup/', views.signup_view, name='signup'),
    path('logout/', views.logout_view, name='logout'),
    path('switch-user/', views.switch_user_view, name='switch_user'),
    path('profile/', views.profile_view, name='profile'),
    path('profile/update/', views.update_profile_view, name='update_profile'),
    path('profile/password/', views.change_password_view, name='change_password'),

    # Dashboard & Trip CRUD
    path('', views.dashboard_view, name='dashboard'),
    path('trips/create/', views.create_trip_view, name='create_trip'),
    path('trips/<uuid:trip_id>/', views.trip_workspace_view, name='trip_workspace'),
    path('trips/<uuid:trip_id>/edit/', views.edit_trip_view, name='edit_trip'),
    path('trips/<uuid:trip_id>/status/', views.update_trip_status_view, name='update_trip_status'),
    path('trips/<uuid:trip_id>/delete/', views.delete_trip_view, name='delete_trip'),

    # Move CRUD
    path('trips/<uuid:trip_id>/moves/add/', views.add_move_view, name='add_move'),
    path('trips/<uuid:trip_id>/moves/<uuid:move_id>/edit/', views.edit_move_view, name='edit_move'),
    path('trips/<uuid:trip_id>/moves/<uuid:move_id>/delete/', views.delete_move_view, name='delete_move'),

    # Stays CRUD
    path('trips/<uuid:trip_id>/stays/add/', views.add_stay_view, name='add_stay'),
    path('trips/<uuid:trip_id>/stays/<uuid:stay_id>/edit/', views.edit_stay_view, name='edit_stay'),
    path('trips/<uuid:trip_id>/stays/<uuid:stay_id>/delete/', views.delete_stay_view, name='delete_stay'),

    # Taste CRUD (Food & Drink)
    path('trips/<uuid:trip_id>/tastes/add/', views.add_taste_view, name='add_taste'),
    path('trips/<uuid:trip_id>/tastes/<uuid:taste_id>/edit/', views.edit_taste_view, name='edit_taste'),
    path('trips/<uuid:trip_id>/tastes/<uuid:taste_id>/delete/', views.delete_taste_view, name='delete_taste'),

    # Play CRUD (Activities, Sights, Experiences)
    path('trips/<uuid:trip_id>/plays/add/', views.add_play_view, name='add_play'),
    path('trips/<uuid:trip_id>/plays/<uuid:play_id>/edit/', views.edit_play_view, name='edit_play'),
    path('trips/<uuid:trip_id>/plays/<uuid:play_id>/delete/', views.delete_play_view, name='delete_play'),

    # Legacy Navs, Dos, Recs Routes (Aliases for backward compatibility)
    path('trips/<uuid:trip_id>/navs/add/', views.add_move_view, name='add_nav'),
    path('trips/<uuid:trip_id>/navs/<uuid:nav_id>/edit/', views.edit_move_view, name='edit_nav'),
    path('trips/<uuid:trip_id>/navs/<uuid:nav_id>/delete/', views.delete_move_view, name='delete_nav'),
    path('trips/<uuid:trip_id>/dos/add/', views.add_play_view, name='add_do'),
    path('trips/<uuid:trip_id>/dos/<uuid:do_id>/edit/', views.edit_play_view, name='edit_do'),
    path('trips/<uuid:trip_id>/dos/<uuid:do_id>/delete/', views.delete_play_view, name='delete_do'),
    path('trips/<uuid:trip_id>/recs/add/', views.add_taste_view, name='add_rec'),
    path('trips/<uuid:trip_id>/recs/<uuid:rec_id>/edit/', views.edit_taste_view, name='edit_rec'),
    path('trips/<uuid:trip_id>/recs/<uuid:rec_id>/delete/', views.delete_taste_view, name='delete_rec'),
    path('trips/<uuid:trip_id>/recs/<uuid:rec_id>/promote/', views.promote_rec_view, name='promote_rec'),
    path('trips/recommend/<str:rec_token>/', views.public_recommend_view, name='public_recommend'),

    # Membership Management
    path('trips/<uuid:trip_id>/members/invite/', views.invite_member_view, name='invite_member'),
    path('trips/<uuid:trip_id>/members/<uuid:member_id>/update-role/', views.update_member_role_view, name='update_member_role'),
    path('trips/<uuid:trip_id>/members/<uuid:member_id>/remove/', views.remove_member_view, name='remove_member'),

    # Vault Attachments
    path('trips/<uuid:trip_id>/vault/upload/', views.upload_attachment_view, name='upload_attachment'),
    path('trips/<uuid:trip_id>/vault/<uuid:attachment_id>/download/', views.download_attachment_view, name='download_attachment'),
    path('trips/<uuid:trip_id>/vault/<uuid:attachment_id>/delete/', views.delete_attachment_view, name='delete_attachment'),

    # Interactive AJAX Endpoints
    path('items/<str:item_type>/<uuid:item_id>/toggle-status/', views.toggle_item_status_view, name='toggle_status'),
    path('items/<str:item_type>/<uuid:item_id>/reveal-code/', views.reveal_confirmation_code_view, name='reveal_code'),
    path('beta/feedback/', views.submit_beta_feedback_view, name='submit_beta_feedback'),

    # Potential Trips (Pre-Trip Ideas, Specific Polls & Consensus Module)
    path('potential-trips/', potential_views.potential_trips_list_view, name='potential_trips_list'),
    path('potential-trips/create/', potential_views.create_potential_trip_view, name='create_potential_trip'),
    path('potential-trips/<uuid:ptrip_id>/', potential_views.potential_trip_workspace_view, name='potential_trip_workspace'),
    path('potential-trips/<uuid:ptrip_id>/edit/', potential_views.edit_potential_trip_view, name='edit_potential_trip'),
    path('potential-trips/<uuid:ptrip_id>/toggle-section/', potential_views.toggle_potential_trip_section_view, name='toggle_potential_trip_section'),
    path('potential-trips/<uuid:ptrip_id>/polls/create/', potential_views.create_trip_poll_view, name='create_trip_poll'),
    path('potential-trips/<uuid:ptrip_id>/polls/<uuid:poll_id>/edit/', potential_views.edit_trip_poll_view, name='edit_trip_poll'),
    path('potential-trips/<uuid:ptrip_id>/polls/<uuid:poll_id>/toggle/', potential_views.toggle_trip_poll_status_view, name='toggle_trip_poll_status'),
    path('potential-trips/<uuid:ptrip_id>/polls/<uuid:poll_id>/delete/', potential_views.delete_trip_poll_view, name='delete_trip_poll'),
    path('potential-trips/<uuid:ptrip_id>/legacy-poll/edit/', potential_views.edit_legacy_poll_view, name='edit_legacy_poll'),
    path('potential-trips/<uuid:ptrip_id>/legacy-poll/delete/', potential_views.delete_legacy_poll_view, name='delete_legacy_poll'),
    path('potential-trips/<uuid:ptrip_id>/options/add/', potential_views.add_poll_option_view, name='add_poll_option'),
    path('potential-trips/<uuid:ptrip_id>/options/<uuid:option_id>/edit/', potential_views.edit_poll_option_view, name='edit_poll_option'),
    path('potential-trips/<uuid:ptrip_id>/options/<uuid:option_id>/delete/', potential_views.delete_poll_option_view, name='delete_poll_option'),
    path('potential-trips/<uuid:ptrip_id>/lock/', potential_views.lock_potential_trip_selection_view, name='lock_potential_trip_selection'),
    path('potential-trips/<uuid:ptrip_id>/comments/add/', potential_views.add_organizer_comment_view, name='add_organizer_comment'),
    path('potential-trips/<uuid:ptrip_id>/convert/', potential_views.convert_potential_trip_view, name='convert_potential_trip'),
    path('potential-trips/<uuid:ptrip_id>/delete/', potential_views.delete_potential_trip_view, name='delete_potential_trip'),

    # Public Non-User Poll Portal
    path('plan/<str:share_token>/', potential_views.public_poll_view, name='public_poll'),
    path('plan/<str:share_token>/vote/', potential_views.public_poll_submit_view, name='public_poll_submit'),
    path('plan/<str:share_token>/comment/', potential_views.public_poll_comment_view, name='public_poll_comment'),
    path('plan/<str:share_token>/suggest/', potential_views.public_poll_suggest_option_view, name='public_poll_suggest_option'),
    path('plan/<str:share_token>/switch-guest/', potential_views.public_poll_switch_guest_view, name='public_poll_switch_guest'),
]
