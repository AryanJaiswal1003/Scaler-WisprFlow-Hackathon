"""Private S3-compatible object storage; never falls back to ambient credentials."""
import hashlib
import os
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .vision import MAX_UPLOAD_BYTES


class StorageUnavailable(RuntimeError):
    pass


class ObjectStore(Protocol):
    namespace: str
    def put(self, key: str, data: bytes, media_type: str, sha256: str) -> None: ...
    def get(self, key: str, expected_sha256: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


@dataclass(frozen=True)
class S3Settings:
    endpoint: str
    bucket: str
    access_key: str = field(repr=False)
    secret_key: str = field(repr=False)
    region: str = "us-east-1"

    @property
    def namespace(self) -> str:
        return hashlib.sha256(f"{self.endpoint.rstrip('/')}\n{self.bucket}".encode()).hexdigest()

    @classmethod
    def from_environment(cls):
        endpoint = os.getenv("NAGARSUNO_S3_ENDPOINT", "").strip().rstrip("/")
        bucket = os.getenv("NAGARSUNO_S3_BUCKET", "").strip()
        access = os.getenv("NAGARSUNO_S3_ACCESS_KEY", "")
        secret = os.getenv("NAGARSUNO_S3_SECRET_KEY", "")
        try: parsed = urlsplit(endpoint)
        except ValueError as exc: raise StorageUnavailable("S3 storage is not fully configured") from exc
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or not bucket or not access or not secret:
            raise StorageUnavailable("S3 storage is not fully configured")
        if os.getenv("APP_ENV", "development").lower() != "development" and parsed.scheme != "https":
            raise StorageUnavailable("S3 storage requires HTTPS outside development")
        return cls(endpoint, bucket, access, secret, os.getenv("NAGARSUNO_S3_REGION", "us-east-1"))


class S3ObjectStore:
    def __init__(self, settings: S3Settings, client=None):
        self.settings = settings
        self.namespace = settings.namespace
        self.client = client or boto3.client("s3", endpoint_url=settings.endpoint, aws_access_key_id=settings.access_key, aws_secret_access_key=settings.secret_key, region_name=settings.region, config=Config(connect_timeout=5, read_timeout=20, retries={"max_attempts": 1}, s3={"addressing_style": "path"}))

    def put(self, key: str, data: bytes, media_type: str, sha256: str) -> None:
        if hashlib.sha256(data).hexdigest() != sha256 or len(data) > MAX_UPLOAD_BYTES:
            raise StorageUnavailable("Invalid object content")
        try:
            self.client.put_object(Bucket=self.settings.bucket, Key=key, Body=data, ContentType=media_type, Metadata={"sha256": sha256})
        except (BotoCoreError, ClientError, OSError) as exc:
            raise StorageUnavailable("Object upload failed") from exc

    def get(self, key: str, expected_sha256: str) -> bytes:
        try:
            result = self.client.get_object(Bucket=self.settings.bucket, Key=key)
            stream = result["Body"]
            try: data = stream.read(MAX_UPLOAD_BYTES + 1)
            finally: stream.close()
        except (BotoCoreError, ClientError, OSError, KeyError) as exc:
            raise StorageUnavailable("Object retrieval failed") from exc
        if len(data) > MAX_UPLOAD_BYTES or hashlib.sha256(data).hexdigest() != expected_sha256:
            raise StorageUnavailable("Object integrity check failed")
        return data

    def delete(self, key: str) -> None:
        try:
            self.client.delete_object(Bucket=self.settings.bucket, Key=key)
        except (BotoCoreError, ClientError, OSError) as exc:
            raise StorageUnavailable("Object deletion failed") from exc


def configured_store(expected_namespace: str | None = None) -> S3ObjectStore:
    settings = S3Settings.from_environment()
    if expected_namespace is not None and settings.namespace != expected_namespace:
        raise StorageUnavailable("Configured object store does not match the asset")
    return S3ObjectStore(settings)
