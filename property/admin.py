from django.contrib import admin

from .models import Amenity, Occupancy, Property, PropertyImage, Reservation, Review, ReviewReport


class Photos(admin.TabularInline):
    model = PropertyImage
    extra = 0


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):
    list_display = ("title", "city", "price", "currency", "published")
    inlines = [Photos]


admin.site.register(Amenity)


@admin.register(Reservation, Occupancy)
class HistoryAdmin(admin.ModelAdmin):
    # Dates and amounts must stay in sync with inventory.
    list_display = ("id", "property", "start_date", "end_date")
    ordering = ("-start_date",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("listing", "rating", "body", "created_at", "hidden")
    list_filter = ("hidden", "rating")
    readonly_fields = ("reservation", "rating", "body", "created_at")
    list_select_related = ("reservation__property",)
    actions = ("hide", "restore")

    @admin.display(description="Home")
    def listing(self, obj):
        return obj.reservation.property.title

    @admin.action(description="Hide selected reviews", permissions=["change"])
    def hide(self, request, queryset):
        queryset.update(hidden=True)

    @admin.action(description="Restore selected reviews", permissions=["change"])
    def restore(self, request, queryset):
        queryset.update(hidden=False)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ReviewReport)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("review", "reason", "created_at", "resolved")
    list_filter = ("resolved",)
    readonly_fields = ("review", "reporter", "reason", "created_at")
    list_select_related = ("review__reservation__property",)
    actions = ("resolve",)

    @admin.action(description="Resolve selected reports", permissions=["change"])
    def resolve(self, request, queryset):
        queryset.update(resolved=True)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
