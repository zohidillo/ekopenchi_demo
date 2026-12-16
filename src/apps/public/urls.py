from django.contrib.sitemaps.views import sitemap
from django.urls import path

import src.apps.public.calculator as calculator
import src.apps.public.leads as leads
import src.apps.public.views as views
from src.apps.public.sitemaps import SITEMAPS

urlpatterns = [
    path("", views.HomeView.as_view(), name="public-home"),
    path("ishlar/", views.WorkListView.as_view(), name="public-works"),
    path("ishlar/<int:pk>-<slug:slug>/", views.WorkDetailView.as_view(), name="public-work-detail"),
    path("kalkulyator/", calculator.CalculatorView.as_view(), name="public-calculator"),
    path("kalkulyator/narx/", calculator.price_view, name="public-calculator-price"),
    path("ariza/", leads.lead_view, name="public-lead"),
    path("ariza/rahmat/", leads.LeadThanksView.as_view(), name="public-lead-thanks"),
    path("robots.txt", views.robots_txt, name="public-robots"),
    path("sitemap.xml", views.public_page(sitemap), {"sitemaps": SITEMAPS}, name="public-sitemap"),
]
