from django.urls import path

import src.apps.core.views.calculator as view

urlpatterns = [
    path("", view.calculator_view, name="calc-overview"),
    path("components/", view.CalcComponentListView.as_view(), name="calc-component-list"),
    path("components/create/", view.CalcComponentCreateView.as_view(), name="calc-component-create"),
    path("components/<int:pk>/update/", view.CalcComponentUpdateView.as_view(), name="calc-component-update"),
    path("components/<int:pk>/delete/", view.calc_component_delete_view, name="calc-component-delete"),
    path("templates/", view.CalcTemplateListView.as_view(), name="calc-template-list"),
    path("templates/create/", view.CalcTemplateCreateView.as_view(), name="calc-template-create"),
    path("templates/<int:pk>/update/", view.CalcTemplateUpdateView.as_view(), name="calc-template-update"),
    path("templates/<int:pk>/delete/", view.calc_template_delete_view, name="calc-template-delete"),
    path("test/", view.calc_test_view, name="calc-test"),
    path("estimate/", view.calc_estimate_view, name="calc-estimate"),
]
