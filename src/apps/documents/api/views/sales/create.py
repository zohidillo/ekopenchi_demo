from rest_framework.response import Response
from rest_framework.generics import CreateAPIView
from rest_framework.viewsets import GenericViewSet
from rest_framework.permissions import IsAuthenticated
from rest_framework.status import HTTP_200_OK, HTTP_400_BAD_REQUEST

import src.documents.models as models
import src.apps.documents.api.serializers as serializers


class CreateDocOrderAPIView(CreateAPIView, GenericViewSet):
    """ creating doc order and doc order items together """
    queryset = models.DocOrder.objects.select_related("customer", "created_by", "modified_by")
    serializer_class = serializers.PostDocOrderSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        try:
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            order = serializer.save(created_by=request.user)
            return Response({"msg": "Doc order created", "order_id": order.id}, status=HTTP_200_OK)
        except Exception as e:
            return Response({"error": str(e)}, status=HTTP_400_BAD_REQUEST)
