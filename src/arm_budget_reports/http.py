import logging
import time

import requests

try:
    import truststore
except ImportError:
    truststore = None

from . import config

if truststore is not None:
    truststore.inject_into_ssl()

log = logging.getLogger(__name__)


class Client:
    def __init__(self, delay: float = 0.15, timeout: int = 120):
        self.delay = delay
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": config.USER_AGENT})

    def get(self, url: str, **kwargs) -> requests.Response:
        last_error = None
        for attempt in range(4):
            try:
                response = self.session.get(url, timeout=self.timeout, **kwargs)
                response.raise_for_status()
                if self.delay:
                    time.sleep(self.delay)
                return response
            except requests.RequestException as error:
                last_error = error
                if attempt < 3:
                    time.sleep(2 ** attempt)
        raise RuntimeError(f"Unable to download {url}: {last_error}") from last_error

    def post(self, url: str, **kwargs) -> requests.Response:
        last_error = None
        for attempt in range(4):
            try:
                response = self.session.post(url, timeout=self.timeout, **kwargs)
                response.raise_for_status()
                if self.delay:
                    time.sleep(self.delay)
                return response
            except requests.RequestException as error:
                last_error = error
                if attempt < 3:
                    time.sleep(2 ** attempt)
        raise RuntimeError(f"Unable to post to {url}: {last_error}") from last_error

    def download(self, url: str, path) -> tuple[int, str]:
        import hashlib

        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".part")
        digest = hashlib.sha256()
        size = 0
        try:
            with self.get(url, stream=True) as response:
                content_type = response.headers.get("Content-Type", "")
                if "text/html" in content_type.lower():
                    raise ValueError(f"Expected a file, received HTML: {url}")
                with temporary.open("wb") as stream:
                    for chunk in response.iter_content(1024 * 1024):
                        if chunk:
                            stream.write(chunk)
                            digest.update(chunk)
                            size += len(chunk)
            if size == 0:
                raise ValueError(f"Empty response: {url}")
            temporary.replace(path)
            return size, digest.hexdigest()
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
