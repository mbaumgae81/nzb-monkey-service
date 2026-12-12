"""Minimal SABnzbd API client; only service-owned jobs are resumed."""
import json
import mimetypes
import uuid
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen


class DeliveryNotAccepted(RuntimeError):
    """Explicit rejection: safe to retry, unlike an uncertain POST response."""


class SabClient:
    def __init__(self, base_url, api_key, category=""):
        self.base_url = base_url.rstrip("/") + "/"
        self.api_key = api_key
        self.category = category

    def _url(self, parameters):
        parameters = {**parameters, "apikey": self.api_key, "output": "json"}
        return urljoin(self.base_url, "api?" + urlencode(parameters))

    def available(self):
        from urllib.error import HTTPError
        try:
            with urlopen(Request(self._url({"mode": "version"})), timeout=10) as response:
                payload = json.loads(response.read())
        except HTTPError as error:
            error.close()
            raise RuntimeError('SABnzbd-Verfügbarkeit nicht bestätigt.') from None
        if not isinstance(payload, dict) or not payload.get('version'):
            raise RuntimeError('SABnzbd-Verfügbarkeit nicht bestätigt.')
        return True

    def upload(self, file_path, nzbname, category, paused, password=""):
        boundary = "----nzb-monkey-" + uuid.uuid4().hex
        data = bytearray()
        def part(name, value, filename=None):
            data.extend(("--" + boundary + "\r\n").encode())
            disposition = 'Content-Disposition: form-data; name="' + name + '"'
            if filename:
                disposition += '; filename="' + filename + '"'
            data.extend((disposition + "\r\n").encode())
            if filename:
                data.extend(("Content-Type: " + (mimetypes.guess_type(filename)[0] or "application/x-nzb") + "\r\n").encode())
            data.extend(b"\r\n")
            data.extend(value if isinstance(value, bytes) else str(value).encode())
            data.extend(b"\r\n")
        with open(file_path, "rb") as nzb:
            part("nzbfile", nzb.read(), "upload.nzb")
        part('password',password)
        # nzbname is supplied only in the query. CherryPy merges duplicate
        # query/body fields into a list, which SAB's filename parser rejects.
        data.extend(("--" + boundary + "--\r\n").encode())
        request = Request(self._url({"mode": "addfile", "nzbname": nzbname, "cat": category, "priority": -2 if paused else 0}),
                          data=bytes(data), method="POST",
                          headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        with urlopen(request, timeout=30) as response:
            payload = json.loads(response.read())
        if not payload.get("status"):
            raise DeliveryNotAccepted("SABnzbd hat die NZB abgelehnt.")
        ids = payload.get("nzo_ids") or ([payload["nzo_id"]] if payload.get("nzo_id") else [])
        if not ids:
            raise RuntimeError("SABnzbd lieferte keine Job-ID.")
        return ids

    def resume(self, nzo_id):
        request = Request(self._url({"mode": "queue", "name": "resume", "value": nzo_id}), data=b"", method="POST")
        with urlopen(request, timeout=30) as response:
            payload = json.loads(response.read())
        if not payload.get("status"):
            raise RuntimeError("SABnzbd hat das Fortsetzen nicht bestätigt.")
