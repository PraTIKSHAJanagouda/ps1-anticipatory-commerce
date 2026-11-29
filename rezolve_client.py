"""Rezolve Labs API client (Semantic Product Search + Managed Knowledge Retrieval).

Uses Python standard library only. Loads credentials from .env (never hard-coded).
Counts every Rezolve search call via tools.record_search(1) and falls back cleanly
to local tools.search() if credentials are absent or the API is unreachable.
"""
import json
import mimetypes
import os
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_API_BASE = "https://api.rezolvelabs.com/api/v1"


def load_dotenv(env_path: Optional[Path] = None) -> Dict[str, str]:
    """Parse key=value pairs from .env into a dict and populate unset os.environ keys."""
    if env_path is None:
        env_path = Path(__file__).resolve().with_name(".env")
    loaded: Dict[str, str] = {}
    if not env_path.exists():
        return loaded
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            loaded[key] = val
            os.environ.setdefault(key, val)
    return loaded


def _encode_multipart(field_name: str, file_path: Path) -> Tuple[bytes, str]:
    """Encode a single file upload as multipart/form-data."""
    boundary = f"----RezolveBoundary{uuid.uuid4().hex}"
    mime_type = mimetypes.guess_type(str(file_path))[0] or "text/csv"
    file_bytes = file_path.read_bytes()
    parts = [
        f"--{boundary}\r\n".encode("utf-8"),
        (
            f'Content-Disposition: form-data; name="{field_name}"; '
            f'filename="{file_path.name}"\r\n'
        ).encode("utf-8"),
        f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"),
        file_bytes,
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class RezolveClient:
    """Wrapper around Rezolve Labs Managed Knowledge Retrieval & Semantic Product Search."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        kb_id: Optional[str] = None,
        api_base: Optional[str] = None,
        timeout: float = 4.0,
    ):
        load_dotenv()
        self.api_key = api_key if api_key is not None else os.environ.get("REZOLVE_API_KEY", "").strip()
        self.kb_id = kb_id if kb_id is not None else os.environ.get("REZOLVE_KB_ID", "").strip()
        self.api_base = (api_base or os.environ.get("REZOLVE_API_BASE") or DEFAULT_API_BASE).rstrip("/")
        self.timeout = timeout
        self.api_reachable = True
        self.rezolve_calls = 0
        self.fallback_calls = 0

    @property
    def is_configured(self) -> bool:
        """Return True if a non-placeholder API key and KB ID are available."""
        if not self.api_key or not self.kb_id:
            return False
        if self.api_key.startswith("your_") or self.kb_id.startswith("your_"):
            return False
        return True

    def _request_json(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        raw_body: Optional[bytes] = None,
        content_type: str = "application/json",
    ) -> Dict[str, Any]:
        url = f"{self.api_base}{path}"
        headers = {
            "X-API-KEY": self.api_key,
            "Accept": "application/json",
        }
        data = raw_body
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
        if data is not None:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}

    @staticmethod
    def _to_rezolve_filters(filters: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Map local filter keys to Rezolve Labs filter schema (price_lte / price_gte)."""
        out: Dict[str, Any] = {}
        for k, v in (filters or {}).items():
            if v is None:
                continue
            if k == "max_price":
                out["price_lte"] = int(v)
            elif k == "min_price":
                out["price_gte"] = int(v)
            else:
                out[k] = v
        return out

    @staticmethod
    def _normalise_hit(item: Dict[str, Any]) -> Dict[str, Any]:
        """Normalise a Rezolve search hit into the local catalogue dict shape."""
        meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        pid = item.get("id") or item.get("product_id") or meta.get("product_id") or ""
        price_val = item.get("price", meta.get("price", 0))
        try:
            price_int = int(float(price_val))
        except (TypeError, ValueError):
            price_int = 0
        return {
            "product_id": str(pid),
            "title": item.get("title", meta.get("title", "")),
            "brand": item.get("brand", meta.get("brand", "")),
            "category": item.get("category", meta.get("category", "")),
            "colour": item.get("colour", meta.get("colour", "")),
            "size": str(item.get("size", meta.get("size", "")) or ""),
            "price": price_int,
            "description": item.get("description", meta.get("description", "")),
            "score": item.get("score", 0),
        }

    def semantic_search(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        k: int = 5,
    ) -> Tuple[List[Dict[str, Any]], bool]:
        """Call Rezolve Semantic Product Search. Returns (hits, has_more)."""
        payload = {
            "knowledgeBaseId": self.kb_id,
            "query": query or "product",
            "filters": self._to_rezolve_filters(filters),
            "limit": k,
        }
        resp = self._request_json("POST", "/product-discovery/search", payload=payload)
        box = resp.get("data") if isinstance(resp.get("data"), dict) and "results" in resp["data"] else resp
        raw_results = box.get("results") or []
        has_more = bool(box.get("hasMore", False))
        hits = [self._normalise_hit(r) for r in raw_results if (r.get("id") or r.get("product_id"))]
        return hits, has_more

    def search_with_fallback(
        self,
        tools: Any,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        k: int = 5,
        use_rezolve: bool = True,
    ) -> Tuple[List[Dict[str, Any]], bool, str]:
        """Run Rezolve semantic search (counted via tools.record_search) or fall back to tools.search.

        Returns (hits, has_more, backend_used).
        """
        if use_rezolve and self.is_configured and self.api_reachable:
            try:
                tools.record_search(1)
                self.rezolve_calls += 1
                hits, has_more = self.semantic_search(query=query, filters=filters, k=k)
                return hits, has_more, "rezolve"
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, OSError):
                # Disable further network retries for this run after an unreachable/auth failure
                self.api_reachable = False

        self.fallback_calls += 1
        hits = tools.search(query=query, filters=filters, k=k)
        has_more = len(hits) >= k
        return hits, has_more, "local"

    def upload_catalogue(self, catalogue_path: Path, kb_name: str = "PS1 catalogue") -> Dict[str, str]:
        """Run the 3-step Managed Knowledge Retrieval setup (create KB, upload CSV, poll ready)."""
        if not self.api_key or self.api_key.startswith("your_"):
            raise RuntimeError("REZOLVE_API_KEY must be set in environment or .env before setup.")

        kb_resp = self._request_json(
            "POST",
            "/developer-platform/knowledge-bases",
            payload={"name": kb_name},
        )
        kb_id = (kb_resp.get("data") or kb_resp)["id"]

        body, ctype = _encode_multipart("file", catalogue_path)
        doc_resp = self._request_json(
            "POST",
            f"/developer-platform/knowledge-bases/{kb_id}/documents",
            raw_body=body,
            content_type=ctype,
        )
        doc_id = (doc_resp.get("data") or doc_resp)["id"]

        status = "processing"
        doc_data: Dict[str, Any] = {}
        for _ in range(30):
            poll = self._request_json(
                "GET",
                f"/developer-platform/knowledge-bases/{kb_id}/documents/{doc_id}",
            )
            doc_data = poll.get("data") or poll
            status = str(doc_data.get("status", "")).lower()
            if status == "ready":
                break
            if status in ("failed", "error"):
                raise RuntimeError(f"Rezolve document indexing failed: {doc_data}")
            time.sleep(1.0)

        self.kb_id = kb_id
        return {
            "kb_id": kb_id,
            "doc_id": doc_id,
            "status": status,
            "availableFilters": str(doc_data.get("availableFilters", [])),
        }


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Setup or test Rezolve Labs Knowledge Base")
    ap.add_argument("--setup", action="store_true", help="Upload catalogue.csv to Rezolve Labs")
    ap.add_argument("--query", help="Run a test semantic search query")
    args = ap.parse_args()

    client = RezolveClient()
    if args.setup:
        cat_path = Path(__file__).resolve().with_name("catalogue.csv")
        info = client.upload_catalogue(cat_path)
        print("Rezolve setup complete:", json.dumps(info, indent=2))
    elif args.query:
        hits, more = client.semantic_search(args.query, k=5)
        print("hasMore:", more)
        for h in hits:
            print(h["product_id"], h["price"], h["size"], h["title"])
    else:
        print("Configured:", client.is_configured, "API base:", client.api_base)
