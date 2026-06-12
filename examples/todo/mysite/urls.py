from django.http import JsonResponse
from django.urls import path


def home(request):
    return JsonResponse({"app": "todo", "served_by": "serverchi"})


urlpatterns = [path("", home)]
