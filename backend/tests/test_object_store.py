import hashlib
from io import BytesIO

import boto3
import pytest
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app.object_store import S3ObjectStore, S3Settings, StorageUnavailable, configured_store


def test_s3_adapter_put_get_delete_and_integrity():
    settings = S3Settings("http://127.0.0.1:9000", "synthetic-private", "test-key", "test-secret")
    client = boto3.client("s3", endpoint_url=settings.endpoint, aws_access_key_id=settings.access_key, aws_secret_access_key=settings.secret_key, region_name=settings.region)
    store = S3ObjectStore(settings, client=client)
    content = b"synthetic image bytes"
    checksum = hashlib.sha256(content).hexdigest()
    assert "test-secret" not in repr(settings) and "test-key" not in repr(settings)
    with Stubber(client) as stub:
        stub.add_response("put_object", {}, {"Bucket": settings.bucket, "Key": "test/key", "Body": content, "ContentType": "image/png", "Metadata": {"sha256": checksum}})
        stub.add_response("get_object", {"Body": StreamingBody(BytesIO(content), len(content))}, {"Bucket": settings.bucket, "Key": "test/key"})
        stub.add_response("get_object", {"Body": StreamingBody(BytesIO(b"corrupt"), 7)}, {"Bucket": settings.bucket, "Key": "test/key"})
        stub.add_response("delete_object", {}, {"Bucket": settings.bucket, "Key": "test/key"})
        store.put("test/key", content, "image/png", checksum)
        assert store.get("test/key", checksum) == content
        with pytest.raises(StorageUnavailable, match="integrity"):
            store.get("test/key", checksum)
        store.delete("test/key")


def test_s3_requires_explicit_configuration_and_matching_namespace(monkeypatch):
    for key in ("NAGARSUNO_S3_ENDPOINT", "NAGARSUNO_S3_BUCKET", "NAGARSUNO_S3_ACCESS_KEY", "NAGARSUNO_S3_SECRET_KEY"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(StorageUnavailable): configured_store()
    monkeypatch.setenv("NAGARSUNO_S3_ENDPOINT", "http://127.0.0.1:9000")
    monkeypatch.setenv("NAGARSUNO_S3_BUCKET", "synthetic-private")
    monkeypatch.setenv("NAGARSUNO_S3_ACCESS_KEY", "test-key")
    monkeypatch.setenv("NAGARSUNO_S3_SECRET_KEY", "test-secret")
    with pytest.raises(StorageUnavailable, match="does not match"): configured_store("different-namespace")
    monkeypatch.setenv("NAGARSUNO_S3_ENDPOINT", "https://user:secret@example.test")
    with pytest.raises(StorageUnavailable): configured_store()
    monkeypatch.setenv("NAGARSUNO_S3_ENDPOINT", "http://127.0.0.1:9000")
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(StorageUnavailable): configured_store()
