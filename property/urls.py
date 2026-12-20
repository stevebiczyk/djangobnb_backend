from django.urls import path
from . import api, bookings, hosting, reviews

urlpatterns = [
    path("reservations/<uuid:pk>/review/", reviews.review),
    path("reviews/<uuid:pk>/report/", reviews.report),
    path("hosting/", hosting.dashboard),
    path("<uuid:pk>/photos/", hosting.photos),
    path("<uuid:pk>/quote/", bookings.quote),
    path("<uuid:pk>/blocks/", bookings.host_blocks),
    path("<uuid:pk>/blocks/<int:block_id>/release/", bookings.release_block),
    path("reservations/<uuid:pk>/cancel/", bookings.cancel),
    path('', api.properties_list, name='api_properties_list'),
    path('create/', api.create_property, name='api_create_property'),
    path('<uuid:pk>/', api.properties_detail, name='api_properties_detail'),
    path('<uuid:pk>/booking/', bookings.book_property, name='api_book_property'),
    path('reservations/mine/', api.my_reservations, name='my_reservations'),
    path('<uuid:pk>/reservations/', api.property_reservations, name='api_property_reservations'),
    path('<uuid:pk>/toggle_favorite/', api.toggle_favorite, name='toggle_favorite'),
    # path('toggle_favorite/', api.toggle_favorite, name='api_toggle_favorite'),
]