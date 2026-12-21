import asyncio
import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib import error, request

from previs.config.settings import settings


def _safe_segment(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", (value or "").strip()) or "default"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MinioArtifactUploader:
    """Lightweight S3 Signature V4 uploader for MinIO without requiring external SDKs."""

    def __init__(
        self,
        endpoint: str | None = None,
        bucket: str | None = None,
        access_key: str | None = None,
        secret_key: str | None = None,
        region: str = "us-east-1",
    ) -> None:
        raw_endpoint = (
            endpoint
            or os.getenv("MINIO_ENDPOINT")
            or getattr(settings, "minio_endpoint", None)
            or "http://localhost:9000"
        ).strip().rstrip("/")
        if not raw_endpoint.startswith(("http://", "https://")):
            raw_endpoint = f"http://{raw_endpoint}"
        self.endpoint = raw_endpoint
        self.bucket = _safe_segment(
            bucket
            or os.getenv("MINIO_BUCKET")
            or getattr(settings, "minio_bucket", None)
            or "previs-artifacts"
        )
        self.access_key = (
            access_key
            or os.getenv("MINIO_ROOT_USER")
            or os.getenv("MINIO_ACCESS_KEY")
            or "minioadmin"
        ).strip()
        self.secret_key = (
            secret_key
            or os.getenv("MINIO_ROOT_PASSWORD")
            or os.getenv("MINIO_SECRET_KEY")
            or "minioadmin"
        ).strip()
        self.region = region

    def _sign(self, key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

    def _signing_key(self, date_stamp: str) -> bytes:
        k_date = self._sign(f"AWS4{self.secret_key}".encode("utf-8"), date_stamp)
        k_region = self._sign(k_date, self.region)
        k_service = self._sign(k_region, "s3")
        return self._sign(k_service, "aws4_request")

    def _signed_request(self, method: str, object_key: str, payload: bytes = b"", content_type: str = "application/octet-stream") -> dict[str, Any]:
        clean_key = object_key.lstrip("/")
        host = self.endpoint.split("://", 1)[1]
        now = datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(payload).hexdigest()
        canonical_uri = f"/{self.bucket}/{clean_key}"

        canonical_headers = (
            f"host:{host}\n"
            f"x-amz-content-sha256:{payload_hash}\n"
            f"x-amz-date:{amz_date}\n"
        )
        signed_headers = "host;x-amz-content-sha256;x-amz-date"
        canonical_request = "\n".join(
            [method, canonical_uri, "", canonical_headers, signed_headers, payload_hash]
        )
        credential_scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signature = hmac.new(
            self._signing_key(date_stamp),
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        auth_header = (
            f"AWS4-HMAC-SHA256 Credential={self.access_key}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )

        url = f"{self.endpoint}{canonical_uri}"
        headers = {
            "Host": host,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
            "Authorization": auth_header,
        }
        if method == "PUT":
            headers["Content-Type"] = content_type
            headers["Content-Length"] = str(len(payload))

        req = request.Request(url=url, data=payload if method == "PUT" else None, headers=headers, method=method)
        with request.urlopen(req, timeout=5.0) as resp:
            return {"status": resp.status, "url": url, "bucket": self.bucket, "object_key": clean_key}

    def upload_bytes(self, object_key: str, data: bytes, content_type: str = "application/octet-stream") -> dict[str, Any] | None:
        try:
            res = self._signed_request("PUT", object_key=object_key, payload=data, content_type=content_type)
            return {
                "minio_uploaded": True,
                "minio_bucket": self.bucket,
                "minio_object_key": object_key.lstrip("/"),
                "minio_url": res["url"],
            }
        except (error.URLError, error.HTTPError, TimeoutError, OSError):
            return None


class PostgresPersistenceAdapter:
    """PostgreSQL-backed namespace store with JSON file fallback and async lock."""

    def __init__(
        self,
        adapter_name: str = "postgres",
        base_dir: str | None = None,
        dsn: str | None = None,
    ) -> None:
        self.adapter_name = adapter_name
        raw_dir = (base_dir or getattr(settings, "local_data_dir", None) or ".data/previs").strip()
        self.base_dir = Path(raw_dir)
        self.dsn = (
            dsn
            or os.getenv("DATABASE_URL")
            or os.getenv("POSTGRES_DSN")
            or getattr(settings, "database_url", None)
            or "postgresql://previs:previs@localhost:5432/previs"
        ).strip()
        self._memory: dict[str, dict[str, dict[str, Any]]] = {}
        self._lock = asyncio.Lock()
        self._pg_checked = False
        self._pg_available = False

    def _ns_file(self, namespace: str) -> Path:
        return self.base_dir / "persistence" / f"{_safe_segment(namespace)}.json"

    def _load_ns_sync(self, namespace: str) -> dict[str, dict[str, Any]]:
        if namespace in self._memory:
            return self._memory[namespace]
        path = self._ns_file(namespace)
        data: dict[str, dict[str, Any]] = {}
        if path.exists():
            try:
                parsed = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(parsed, dict):
                    data = {
                        str(k): v
                        for k, v in parsed.items()
                        if isinstance(v, dict)
                    }
            except Exception:
                data = {}
        self._memory[namespace] = data
        return data

    def _save_ns_sync(self, namespace: str, data: dict[str, dict[str, Any]]) -> None:
        try:
            path = self._ns_file(namespace)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _connect_pg_sync(self) -> Any | None:
        if self._pg_checked and not self._pg_available:
            return None
        try:
            import psycopg  # type: ignore[import-not-found]

            conn = psycopg.connect(self.dsn, connect_timeout=3)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS previs_records (
                        namespace TEXT NOT NULL,
                        record_id TEXT NOT NULL,
                        payload JSONB NOT NULL,
                        updated_at_utc TEXT NOT NULL,
                        PRIMARY KEY (namespace, record_id)
                    )
                    """
                )
            conn.commit()
            self._pg_checked = True
            self._pg_available = True
            return conn
        except Exception:
            try:
                import psycopg2  # type: ignore[import-not-found]

                conn = psycopg2.connect(self.dsn, connect_timeout=3)
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS previs_records (
                            namespace TEXT NOT NULL,
                            record_id TEXT NOT NULL,
                            payload JSONB NOT NULL,
                            updated_at_utc TEXT NOT NULL,
                            PRIMARY KEY (namespace, record_id)
                        )
                        """
                    )
                conn.commit()
                self._pg_checked = True
                self._pg_available = True
                return conn
            except Exception:
                self._pg_checked = True
                self._pg_available = False
                return None

    async def get_record(self, namespace: str, record_id: str) -> dict[str, Any] | None:
        async with self._lock:
            conn = self._connect_pg_sync()
            if conn is not None:
                try:
                    with conn:
                        with conn.cursor() as cur:
                            cur.execute(
                                "SELECT payload FROM previs_records WHERE namespace = %s AND record_id = %s",
                                (namespace, str(record_id)),
                            )
                            row = cur.fetchone()
                    conn.close()
                    if row and row[0] is not None:
                        data = row[0] if isinstance(row[0], dict) else json.loads(str(row[0]))
                        if isinstance(data, dict):
                            self._load_ns_sync(namespace)[str(record_id)] = dict(data)
                            return dict(data)
                except Exception:
                    try:
                        conn.close()
                    except Exception:
                        pass

            ns_map = self._load_ns_sync(namespace)
            rec = ns_map.get(str(record_id))
            return dict(rec) if isinstance(rec, dict) else None

    async def upsert_record(
        self,
        namespace: str,
        record_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        async with self._lock:
            key = str(record_id)
            record_copy = dict(data)
            ns_map = self._load_ns_sync(namespace)
            ns_map[key] = record_copy
            self._save_ns_sync(namespace, ns_map)

            conn = self._connect_pg_sync()
            if conn is not None:
                try:
                    with conn:
                        with conn.cursor() as cur:
                            cur.execute(
                                """
                                INSERT INTO previs_records (namespace, record_id, payload, updated_at_utc)
                                VALUES (%s, %s, %s::jsonb, %s)
                                ON CONFLICT (namespace, record_id)
                                DO UPDATE SET payload = EXCLUDED.payload, updated_at_utc = EXCLUDED.updated_at_utc
                                """,
                                (namespace, key, json.dumps(record_copy), _utc_now_iso()),
                            )
                    conn.close()
                except Exception:
                    try:
                        conn.close()
                    except Exception:
                        pass

            return dict(record_copy)

    async def list_records(self, namespace: str, limit: int = 500) -> list[dict[str, Any]]:
        async with self._lock:
            safe_limit = max(1, int(limit))
            conn = self._connect_pg_sync()
            if conn is not None:
                try:
                    with conn:
                        with conn.cursor() as cur:
                            cur.execute(
                                "SELECT record_id, payload FROM previs_records WHERE namespace = %s LIMIT %s",
                                (namespace, safe_limit),
                            )
                            rows = cur.fetchall()
                    conn.close()
                    results: list[dict[str, Any]] = []
                    for rec_id, payload_val in rows:
                        parsed = payload_val if isinstance(payload_val, dict) else json.loads(str(payload_val))
                        if isinstance(parsed, dict):
                            self._load_ns_sync(namespace)[str(rec_id)] = dict(parsed)
                            results.append(dict(parsed))
                    return results
                except Exception:
                    try:
                        conn.close()
                    except Exception:
                        pass

            ns_map = self._load_ns_sync(namespace)
            rows_mem = [dict(v) for v in ns_map.values() if isinstance(v, dict)]
            return rows_mem[:safe_limit]

    async def delete_record(self, namespace: str, record_id: str) -> bool:
        async with self._lock:
            key = str(record_id)
            ns_map = self._load_ns_sync(namespace)
            existed_mem = key in ns_map
            if existed_mem:
                del ns_map[key]
                self._save_ns_sync(namespace, ns_map)

            existed_pg = False
            conn = self._connect_pg_sync()
            if conn is not None:
                try:
                    with conn:
                        with conn.cursor() as cur:
                            cur.execute(
                                "DELETE FROM previs_records WHERE namespace = %s AND record_id = %s",
                                (namespace, key),
                            )
                            existed_pg = (cur.rowcount or 0) > 0
                    conn.close()
                except Exception:
                    try:
                        conn.close()
                    except Exception:
                        pass

            return existed_mem or existed_pg