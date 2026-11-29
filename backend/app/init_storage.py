"""Explicit local bucket bootstrap; existing bucket policies are never changed."""
import time
from botocore.exceptions import BotoCoreError, ClientError

from .object_store import S3ObjectStore, S3Settings, StorageUnavailable


def ensure_bucket(attempts: int = 20, delay: float = 2.0) -> None:
    settings = S3Settings.from_environment()
    store = S3ObjectStore(settings)
    for attempt in range(attempts):
        try:
            try:
                store.client.head_bucket(Bucket=settings.bucket)
            except ClientError as exc:
                code = str(exc.response.get("Error", {}).get("Code", ""))
                if code not in {"404", "NoSuchBucket", "NotFound"}: raise
                try:
                    store.client.create_bucket(Bucket=settings.bucket)
                except ClientError as create_exc:
                    if str(create_exc.response.get("Error", {}).get("Code", "")) not in {"BucketAlreadyOwnedByYou"}: raise
                store.client.head_bucket(Bucket=settings.bucket)
            return
        except (BotoCoreError, ClientError, OSError) as exc:
            if attempt == attempts - 1: raise StorageUnavailable("Object-store bucket initialization failed") from exc
            time.sleep(delay)


if __name__ == "__main__":
    ensure_bucket()
