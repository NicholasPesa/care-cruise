from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from accounts import views as account_views
from cruise import api, staff_views, views
from cruise import model_review

urlpatterns = [
    path("model-review/Zh9EHfJKZR34ERo17aeqls4BQM5pw9f6/", model_review.index, name="model_review"),
    path("model-review/Zh9EHfJKZR34ERo17aeqls4BQM5pw9f6/<str:model>.pdf", model_review.pdf, name="model_review_pdf"),
    path("", views.home, name="home"),
    path("trips/", views.trips, name="trips"),
    path("trips/<int:trip_id>/", views.trip_detail, name="trip_detail"),
    path("catalog/", views.catalog, name="catalog"),
    # accounts
    path("accounts/register/", account_views.register, name="register"),
    path("accounts/register/employee/", account_views.register_employee, name="register_employee"),
    path("accounts/login/", account_views.ThrottledLoginView.as_view(), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/applications/", account_views.applications, name="applications"),
    path("accounts/applications/<int:application_id>/review/", account_views.review_application, name="review_application"),
    path("dashboard/", account_views.dashboard, name="dashboard"),
    # customer bookings (trip id + group number always travel together)
    path("trips/<int:trip_id>/book/", views.book_trip, name="book_trip"),
    path("my-bookings/", views.my_bookings, name="my_bookings"),
    path("trips/<int:trip_id>/groups/<int:group_number>/", views.booking_detail, name="booking_detail"),
    path("trips/<int:trip_id>/groups/<int:group_number>/delete/", views.delete_booking, name="delete_booking"),
    path("trips/<int:trip_id>/groups/<int:group_number>/passengers/add/", views.passenger_form, name="add_passenger"),
    path("trips/<int:trip_id>/groups/<int:group_number>/passengers/<int:passenger_id>/edit/", views.passenger_form, name="edit_passenger"),
    path("trips/<int:trip_id>/groups/<int:group_number>/passengers/<int:passenger_id>/delete/", views.delete_passenger, name="delete_passenger"),
    path("trips/<int:trip_id>/groups/<int:group_number>/rooms/add/", views.add_room, name="add_room"),
    path("trips/<int:trip_id>/groups/<int:group_number>/rooms/<int:stateroom_number>/remove/", views.remove_room, name="remove_room"),
    path("trips/<int:trip_id>/groups/<int:group_number>/packages/buy/", views.buy_package, name="buy_package"),
    path("trips/<int:trip_id>/groups/<int:group_number>/passengers/<int:passenger_id>/packages/<int:package_id>/remove/", views.remove_package, name="remove_package"),
    path("trips/<int:trip_id>/groups/<int:group_number>/pay/", views.pay, name="pay"),
    # staff
    path("analytics/", staff_views.analytics, name="analytics"),
    path("staff/", staff_views.dashboard, name="staff"),
    path("staff/bookings/", staff_views.bookings, name="staff_bookings"),
    path("staff/payments/", staff_views.payments, name="staff_payments"),
    path("staff/catalog/<slug:key>/", staff_views.table_list, name="table_list"),
    path("staff/catalog/<slug:key>/new/", staff_views.table_create, name="table_create"),
    path("staff/catalog/<slug:key>/<str:pk>/edit/", staff_views.table_edit, name="table_edit"),
    path("staff/catalog/<slug:key>/<str:pk>/delete/", staff_views.table_delete, name="table_delete"),
    # JSON API
    path("api/v1/trips/", api.trips, name="api_trips"),
    path("api/v1/trips/<int:trip_id>/", api.trip, name="api_trip"),
    path("api/v1/my-bookings/", api.my_bookings, name="api_my_bookings"),
    path("api/v1/trips/<int:trip_id>/groups/<int:group_number>/", api.booking, name="api_booking"),
    path("api/v1/trips/<int:trip_id>/groups/<int:group_number>/payments/", api.payments, name="api_payments"),
    path("api/v1/analytics/", api.analytics_data, name="api_analytics"),
    path("admin/", admin.site.urls),
]
