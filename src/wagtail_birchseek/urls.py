from django.urls import path

from .views import DeliverView

app_name = "wagtail_birchseek"

urlpatterns = [path("deliver/", DeliverView.as_view(), name="deliver")]
