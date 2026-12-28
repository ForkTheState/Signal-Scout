from django.contrib import admin
from .models import Target, Watcher, TrackedTarget, DeviceMAC, DeploymentLocation, FalsePositiveFilter, Definition, DefinitionOUI, DefinitionName, FirmwareRelease, FirmwareBinary
import csv
import io
from datetime import date
from django import forms
from django.contrib import admin, messages
from django.shortcuts import redirect, render
from django.urls import path
from .models import Target, Watcher, TrackedTarget, DeviceMAC, DeploymentLocation, FalsePositiveFilter, Definition, DefinitionOUI, DefinitionName, FirmwareRelease, FirmwareBinary

class DeviceMACInline(admin.TabularInline):
    model = DeviceMAC
    extra = 1

@admin.register(TrackedTarget)
class TrackedTargetAdmin(admin.ModelAdmin):
    ordering = ('alias',)
    list_display = ('alias', 'car_number', 'license_plate', 'operator')
    search_fields = ('alias', 'car_number', 'license_plate', 'operator', 'macs__mac_address', 'macs__description', 'notes')
    list_filter = ('is_active', 'operator')
    inlines = [DeviceMACInline]

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "bulk-add-macs/",
                self.admin_site.admin_view(self.bulk_add_macs_view),
                name="targets_trackedtarget_bulk_add_macs",
            ),
        ]
        return custom_urls + urls

    def bulk_add_macs_view(self, request):
        if request.method == "POST":
            form = BulkDeviceMACForm(request.POST, request.FILES)
            if form.is_valid():
                raw = ""
                if form.cleaned_data.get("csv_file"):
                    raw = form.cleaned_data["csv_file"].read().decode("utf-8-sig")
                elif form.cleaned_data.get("csv_text"):
                    raw = form.cleaned_data["csv_text"]

                if not raw.strip():
                    messages.error(request, "Please paste CSV text or upload a CSV file.")
                    return redirect(request.path)

                reader = csv.reader(io.StringIO(raw.strip()))
                added, skipped, linked, errors = 0, 0, 0, []

                for line_no, row in enumerate(reader, start=1):
                    if not row or all(not c.strip() for c in row):
                        continue
                    if line_no == 1 and row[0].strip().lower() in ("tracked_target", "alias"):
                        continue
                    if len(row) < 2:
                        errors.append(f"Line {line_no}: expected at least 2 columns, got {row}")
                        continue

                    target_name = row[0].strip()
                    mac = row[1].strip().lower()
                    desc = row[2].strip() if len(row) > 2 else ""
                    if desc.lower() == "[empty]":
                        desc = ""

                    tt = TrackedTarget.objects.filter(alias__iexact=target_name).first()
                    if not tt:
                        errors.append(f"Line {line_no}: TrackedTarget '{target_name}' not found")
                        continue

                    _, created = DeviceMAC.objects.get_or_create(
                        tracked_target=tt,
                        mac_address=mac,
                        defaults={"description": desc},
                    )
                    if created:
                        added += 1
                    else:
                        skipped += 1

                    # Backfill historical Target detections for this MAC
                    update_fields = {"tracked_target": tt}
                    if tt.operator:
                        update_fields["operator"] = tt.operator
                    linked += Target.objects.filter(
                        mac_address__iexact=mac,
                        tracked_target__isnull=True,
                    ).update(**update_fields)

                if added or linked:
                    messages.success(request, f"Added {added} DeviceMAC(s), linked {linked} historical Target detection(s).")
                if skipped:
                    messages.info(request, f"Skipped {skipped} already-existing MAC(s).")
                for err in errors:
                    messages.error(request, err)

                return redirect("admin:targets_trackedtarget_changelist")
        else:
            form = BulkDeviceMACForm()

        context = {
            **self.admin_site.each_context(request),
            "title": "Bulk Add Device MACs",
            "form": form,
        }
        return render(request, "admin/targets/bulk_add_macs.html", context)

class BulkDeviceMACForm(forms.Form):
    csv_text = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "rows": 14,
                "cols": 80,
                "placeholder": "tracked_target, mac_address, description\nCar 105, aa:bb:cc:dd:ee:ff, AXON BT",
            }
        ),
        help_text="Paste CSV rows or upload a CSV. Leave description blank if none.",
    )
    csv_file = forms.FileField(required=False, help_text="Upload a .csv file.")

@admin.register(Target)
class TargetAdmin(admin.ModelAdmin):
    list_display = ('timestamp', 'mac_address', 'tracked_target', 'operator', 'channel', 'device_name', 'area', 'uploaded_by__mac_address')
    search_fields = ('mac_address', 'tracked_target__alias', 'operator', 'network_type', 'device_name', 'area', 'uploaded_by__mac_address')
    date_hierarchy = 'timestamp'
    list_filter = ('timestamp', 'network_type', 'operator', 'area')

    def get_search_results(self, request, queryset, search_term):
        try:
            parsed_date = date.fromisoformat(search_term.strip())
            return queryset.filter(timestamp__date=parsed_date), False
        except ValueError:
            return super().get_search_results(request, queryset, search_term)

@admin.register(Watcher)
class WatcherAdmin(admin.ModelAdmin):
    list_display = ('mac_address', 'device_type', 'deployment_location', 'firmware_version', "notes", 'is_active', 'auto_update_enabled', 'last_uploaded', 'last_seen')
    search_fields = ('mac_address', 'device_type', 'deployment_location__name', 'is_active', 'last_seen', 'firmware_version')
    list_filter = ('is_active', 'device_type', 'deployment_location')
    ordering = ('-is_active', '-last_seen')

@admin.register(DeploymentLocation)
class DeploymentLocationAdmin(admin.ModelAdmin):
    list_display = ('name', 'latitude', 'longitude')
    search_fields = ('name', 'notes')

@admin.register(FalsePositiveFilter)
class FalsePositiveFilterAdmin(admin.ModelAdmin):
    list_display = ('name', 'notes', 'mac_address', 'mac_oui', 'device_name', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name', 'mac_address', 'mac_oui', 'device_name', "notes")

class DefinitionOUIInline(admin.TabularInline):
    model = DefinitionOUI
    extra = 1

class DefinitionNameInline(admin.TabularInline):
    model = DefinitionName
    extra = 1

@admin.register(Definition)
class DefinitionAdmin(admin.ModelAdmin):
    list_display = ('definition_name', 'definition_type', 'operator', 'confidence', 'is_active', 'notes')
    list_filter = ('definition_type', 'confidence', 'operator', 'is_active')
    search_fields = ('definition_name', 'names__device_name', 'ouis__oui', 'operator', 'notes')
    list_editable = ('definition_type', 'is_active', 'confidence')
    ordering = ('-definition_type', 'definition_name')
    inlines = [DefinitionOUIInline, DefinitionNameInline]

class FirmwareBinaryInline(admin.TabularInline):
    model = FirmwareBinary
    extra = 1

@admin.register(FirmwareRelease)
class FirmwareReleaseAdmin(admin.ModelAdmin):
    list_display = ('version', 'get_hardware_targets', 'release_date', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('version',)
    inlines = [FirmwareBinaryInline]

    def get_hardware_targets(self, obj):
        # Grabs all child binaries and joins their names (e.g., "esp32c6, esp32c3")
        targets = [b.get_hardware_target_display() for b in obj.binaries.all()]
        return ", ".join(targets) if targets else "None"

    get_hardware_targets.short_description = 'Available Targets'
