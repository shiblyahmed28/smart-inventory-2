from typing import Any

from rest_framework import serializers

from ..models import Attachment


class AttachmentSerializer(serializers.ModelSerializer[Attachment]):
    class Meta:
        model = Attachment
        fields = [
            "id", "owner_type", "owner_id", "original_name", "content_type", "size", "sha256", "uploaded_by",
            "created_at",
        ]  # fmt: skip
        read_only_fields = fields


class OwnerQuerySerializer(serializers.Serializer[None]):
    owner_type = serializers.CharField(max_length=100)
    owner_id = serializers.UUIDField()


class AttachmentUploadSerializer(OwnerQuerySerializer):
    file = serializers.FileField(allow_empty_file=True)  # emptiness, size and type are judged by the service


class DownloadUrlSerializer(serializers.Serializer[None]):
    url = serializers.CharField()
    expires_in = serializers.IntegerField()


class LogoSerializer(serializers.Serializer[Any]):
    attachment = serializers.UUIDField()
