from rest_framework.viewsets import ModelViewSet

import src.core.models as models
import src.mobile_api.serializers as serializers
from src.mobile_api.pagination import MobilePagination


class BaseViewSet(ModelViewSet):
    pagination_class = MobilePagination

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(modified_by=self.request.user)
