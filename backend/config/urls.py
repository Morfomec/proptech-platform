"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)

urlpatterns = [
    # Django Admin
    path("admin/", admin.site.urls),

    # Authentication & Accounts API
    path("api/v1/auth/", include("apps.accounts.urls")),

    # Properties & Amenities API
    path("api/v1/", include("apps.properties.urls")),

    # Listings API
    path("api/v1/", include("apps.listings.urls")),
    
    # Applications & Tenancies API
    path("api/v1/", include("apps.leasing.urls")),

    #Documents API
    path("api/v1/",include("apps.documents.urls")),

    #Notification API
    path("api/v1/",include("apps.notifications.urls")),

    # Chat API
    path("api/v1/", include("apps.chat.urls")),

    # Subscriptions API
    path("api/v1/", include("apps.subscriptions.urls")),

    # Rent & Payments API
    path("api/v1/", include("apps.rent.urls")),

    # OpenAPI Schema
    path(
        "api/schema/",
        SpectacularAPIView.as_view(),
        name="schema",
    ),

    # Swagger UI
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),

    # ReDoc
    path(
        "api/redoc/",
        SpectacularRedocView.as_view(url_name="schema"),
        name="redoc",
    ),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    from django.contrib.staticfiles.urls import staticfiles_urlpatterns
    urlpatterns += staticfiles_urlpatterns()
