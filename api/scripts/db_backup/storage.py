"""Stockage des copies : S3 (production) ou dossier local (tests, essais), même interface.

Aucune suppression ni aucun écrasement : l'utilisateur S3 n'a pas le droit de supprimer, et l'expiration des copies
est la règle de cycle de vie du bucket.
"""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol

from .config import Settings

_NOT_FOUND = {"404", "NoSuchKey", "NotFound"}


@dataclass(frozen=True)
class Item:
    key: str
    size: int
    modified: datetime


class Storage(Protocol):
    def exists(self, key: str) -> bool: ...
    def upload(self, path: str, key: str, metadata: dict[str, str]) -> None: ...
    def download(self, key: str, path: str) -> dict[str, str]: ...
    def list(self, prefix: str) -> list[Item]: ...


class S3Storage:
    def __init__(self, client: Any, bucket: str):
        self.client = client
        self.bucket = bucket

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
        except Exception as e:  # noqa: BLE001 — ClientError de botocore, sans importer botocore ici
            if str(getattr(e, "response", {}).get("Error", {}).get("Code", "")) in _NOT_FOUND:
                return False
            raise
        return True

    def upload(self, path: str, key: str, metadata: dict[str, str]) -> None:
        # upload_file passe seul en envoi multipart au-delà de son seuil.
        self.client.upload_file(path, self.bucket, key, ExtraArgs={"Metadata": metadata})

    def download(self, key: str, path: str) -> dict[str, str]:
        meta = self.client.head_object(Bucket=self.bucket, Key=key).get("Metadata", {}) or {}
        self.client.download_file(self.bucket, key, path)
        return dict(meta)

    def list(self, prefix: str) -> list[Item]:
        items: list[Item] = []
        kwargs = {"Bucket": self.bucket, "Prefix": prefix}
        while True:
            page = self.client.list_objects_v2(**kwargs)
            for o in page.get("Contents", []) or []:
                items.append(Item(o["Key"], int(o.get("Size", 0)), o["LastModified"]))
            if not page.get("IsTruncated"):
                return sorted(items, key=lambda i: i.key)
            kwargs["ContinuationToken"] = page["NextContinuationToken"]

    def probe(self, prefix: str) -> None:
        self.client.list_objects_v2(Bucket=self.bucket, Prefix=prefix, MaxKeys=1)


class LocalStorage:
    """Dossier local : la copie et ses métadonnées (`<copie>.meta.json`) côte à côte."""

    META = ".meta.json"

    def __init__(self, root: str):
        self.root = root

    def _path(self, key: str) -> str:
        path = os.path.normpath(os.path.join(self.root, key))
        if not path.startswith(os.path.normpath(self.root) + os.sep):
            raise ValueError("clé hors du dossier")
        return path

    def exists(self, key: str) -> bool:
        return os.path.exists(self._path(key))

    def upload(self, path: str, key: str, metadata: dict[str, str]) -> None:
        dest = self._path(key)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(path, "rb") as src, open(dest, "xb") as out:
            shutil.copyfileobj(src, out)
        with open(dest + self.META, "x", encoding="utf-8") as f:
            json.dump(metadata, f)

    def download(self, key: str, path: str) -> dict[str, str]:
        src = self._path(key)
        shutil.copyfile(src, path)
        try:
            with open(src + self.META, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}

    def list(self, prefix: str) -> list[Item]:
        items = []
        for base, _, files in os.walk(self.root):
            for name in files:
                full = os.path.join(base, name)
                key = os.path.relpath(full, self.root).replace(os.sep, "/")
                if key.endswith(self.META) or not key.startswith(prefix):
                    continue
                st = os.stat(full)
                items.append(Item(key, st.st_size, datetime.fromtimestamp(st.st_mtime, timezone.utc)))
        return sorted(items, key=lambda i: i.key)

    def probe(self, prefix: str) -> None:
        if not os.path.isdir(self.root):
            raise FileNotFoundError(self.root)


def s3_from_settings(settings: Settings) -> S3Storage:
    import boto3  # seulement dans l'image du service : les tests passent un faux client
    from botocore.config import Config

    try:
        # Les sommes de contrôle ajoutées par défaut par boto3 ne sont pas acceptées par tous les stockages
        # compatibles S3 : seulement quand l'opération l'exige.
        config = Config(request_checksum_calculation="when_required", response_checksum_validation="when_required")
    except TypeError:
        config = Config()
    client = boto3.client("s3", endpoint_url=settings.s3_endpoint, region_name=settings.s3_region,
                          aws_access_key_id=settings.s3_access_key_id,
                          aws_secret_access_key=settings.s3_secret_access_key, config=config)
    return S3Storage(client, settings.s3_bucket)
