from django.urls import path
from .views import UploadPDFView, upload_page,GenerateWeatherReport,SaveSearch,ClearSearches
from django.views.generic import TemplateView

urlpatterns = [
    path('upload/', upload_page, name='upload-page'),
    path('upload-pdf/', UploadPDFView.as_view(), name='upload-pdf'),
    path('view-map', TemplateView.as_view(template_name='heatmap/view.html'), name='view-map'),
    path('generate-pdf/', GenerateWeatherReport.as_view(), name='generate-pdf'),
    path('save-search/', SaveSearch.as_view(), name='save_search'),
    path('clear-searches/', ClearSearches.as_view(), name='clear_searches'),
]
