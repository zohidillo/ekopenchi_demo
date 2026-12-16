from django.urls import include, path

import src.apps.core.views.leads as leads
import src.apps.core.views.site as view

urlpatterns = [
    path("settings/", view.site_settings_view, name="site-settings"),
    path("works/", view.SiteWorkListView.as_view(), name="site-work-list"),
    path("works/create/", view.SiteWorkCreateView.as_view(), name="site-work-create"),
    path("works/<int:pk>/update/", view.SiteWorkUpdateView.as_view(), name="site-work-update"),
    path("works/<int:pk>/delete/", view.site_work_delete_view, name="site-work-delete"),
    path("works/<int:pk>/toggle/", view.site_work_toggle_view, name="site-work-toggle"),
    path("works/photos/<int:pk>/", view.site_work_photo_view, name="site-work-photo"),
    path("calculator/", include("src.apps.core.urls.calculator")),
    path("leads/", leads.SiteLeadListView.as_view(), name="site-lead-list"),
    path("leads/<int:pk>/", leads.SiteLeadDetailView.as_view(), name="site-lead-detail"),
    path("leads/<int:pk>/status/", leads.lead_status_view, name="site-lead-status"),
    path("leads/<int:pk>/note/", leads.lead_note_view, name="site-lead-note"),
    path("leads/<int:pk>/customer/", leads.lead_customer_view, name="site-lead-customer"),
    path("leads/<int:pk>/deliveries/<int:delivery_pk>/resend/", leads.lead_resend_view, name="site-lead-resend"),
    path("leads/<int:pk>/delete/", leads.lead_delete_view, name="site-lead-delete"),
    path("leads/<int:pk>/drawing.png", leads.lead_drawing_view, name="site-lead-drawing"),
]
