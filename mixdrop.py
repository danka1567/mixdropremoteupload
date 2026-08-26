"""
Mixdrop Advanced Remote Upload API Client
=========================================
Features:
- Remote upload with status polling
- Batch remote uploads
- Folder management (create, rename, list)
- File management (move, rename, duplicate, info)
- Retry logic with exponential backoff
- Rate limiting (max 10 req/sec)
- Logging support
- CLI interface
"""

import requests
import time
import logging
import argparse
import json
from urllib.parse import urlencode
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

# ──────────────────────────────────────────────
# CONFIG
# ──────────────────────────────────────────────

EMAIL   = "narutoanimeinspirationquote@gmail.com"
API_KEY = "FMMwujbTx0Ud3K99DUw"

BASE_API = "https://api.mixdrop.ag"
UPLOAD_API = "https://ul.mixdrop.ag/api"

MAX_REQUESTS_PER_SEC = 10
DEFAULT_POLL_INTERVAL = 5   # seconds between status checks
DEFAULT_POLL_TIMEOUT  = 600 # max seconds to wait for remote upload
MAX_RETRIES = 3

# ──────────────────────────────────────────────
# LOGGING
# ──────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
log = logging.getLogger("mixdrop")

# ──────────────────────────────────────────────
# RATE LIMITER
# ──────────────────────────────────────────────

class RateLimiter:
    def __init__(self, max_per_sec: int = MAX_REQUESTS_PER_SEC):
        self.min_interval = 1.0 / max_per_sec
        self._last_call = 0.0

    def wait(self):
        elapsed = time.time() - self._last_call
        wait_time = self.min_interval - elapsed
        if wait_time > 0:
            time.sleep(wait_time)
        self._last_call = time.time()

rate_limiter = RateLimiter()

# ──────────────────────────────────────────────
# BASE API CLIENT
# ──────────────────────────────────────────────

class MixdropClient:
    def __init__(self, email: str = EMAIL, api_key: str = API_KEY):
        self.email   = email
        self.api_key = api_key
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "MixdropPyClient/1.0"})

    def _base_params(self) -> dict:
        return {"email": self.email, "key": self.api_key}

    def _get(self, endpoint: str, extra_params: dict = {}, retries: int = MAX_RETRIES) -> dict:
        url = f"{BASE_API}/{endpoint}"
        params = {**self._base_params(), **extra_params}

        for attempt in range(1, retries + 1):
            rate_limiter.wait()
            try:
                log.debug(f"GET {url} params={params}")
                r = self.session.get(url, params=params, timeout=30)
                r.raise_for_status()
                data = r.json()
                if not data.get("success"):
                    raise ValueError(f"API error: {data}")
                return data
            except (requests.RequestException, ValueError) as e:
                log.warning(f"Attempt {attempt}/{retries} failed: {e}")
                if attempt < retries:
                    time.sleep(2 ** attempt)  # exponential backoff
                else:
                    raise

    def _post(self, url: str, data: dict = {}, files: dict = {}, retries: int = MAX_RETRIES) -> dict:
        for attempt in range(1, retries + 1):
            rate_limiter.wait()
            try:
                log.debug(f"POST {url}")
                r = self.session.post(url, data=data, files=files, timeout=60)
                r.raise_for_status()
                result = r.json()
                if not result.get("success"):
                    raise ValueError(f"API error: {result}")
                return result
            except (requests.RequestException, ValueError) as e:
                log.warning(f"Attempt {attempt}/{retries} failed: {e}")
                if attempt < retries:
                    time.sleep(2 ** attempt)
                else:
                    raise

# ──────────────────────────────────────────────
# REMOTE UPLOAD
# ──────────────────────────────────────────────

class RemoteUploader(MixdropClient):

    def add_remote_upload(self, url: str, name: str = None, folder: int = None) -> dict:
        """Submit a URL for remote download/upload."""
        params = {"url": url}
        if name:
            params["name"] = name
        if folder is not None:
            params["folder"] = folder

        result = self._get("remoteupload", params)
        log.info(f"Remote upload queued | id={result['result']['id']} | ref={result['result'].get('fileref','pending')}")
        return result["result"]

    def get_remote_status(self, upload_id: str) -> dict:
        """Get the current status of a remote upload by its id."""
        result = self._get("remotestatus", {"id": upload_id})
        return result["result"]

    def wait_for_completion(
        self,
        upload_id: str,
        poll_interval: int = DEFAULT_POLL_INTERVAL,
        timeout: int = DEFAULT_POLL_TIMEOUT,
        progress_callback=None
    ) -> dict:
        """
        Poll until the remote upload completes or errors out.
        Returns the final status dict.
        """
        start = time.time()
        log.info(f"Polling remote upload id={upload_id} ...")

        while True:
            elapsed = time.time() - start
            if elapsed > timeout:
                raise TimeoutError(f"Remote upload {upload_id} timed out after {timeout}s")

            status = self.get_remote_status(upload_id)
            state    = status.get("status", "")
            progress = status.get("progress", "0")

            log.info(f"[id={upload_id}] Status: {state} | Progress: {progress}%")

            if progress_callback:
                progress_callback(upload_id, state, progress)

            if state == "Complete":
                log.info(f"✅ Upload complete! fileref={status.get('fileref')} | url={status.get('url', 'N/A')}")
                return status
            elif state == "Error":
                error = status.get("error", "Unknown error")
                raise RuntimeError(f"Remote upload failed: {error}")

            time.sleep(poll_interval)

    def upload_and_wait(
        self,
        url: str,
        name: str = None,
        folder: int = None,
        poll_interval: int = DEFAULT_POLL_INTERVAL,
        timeout: int = DEFAULT_POLL_TIMEOUT,
        progress_callback=None
    ) -> dict:
        """Submit remote upload and wait for it to finish. Returns final status."""
        info = self.add_remote_upload(url, name=name, folder=folder)
        upload_id = info["id"]
        return self.wait_for_completion(
            upload_id,
            poll_interval=poll_interval,
            timeout=timeout,
            progress_callback=progress_callback
        )

    def batch_upload(
        self,
        urls: list[dict],
        folder: int = None,
        max_workers: int = 5,
        poll_interval: int = DEFAULT_POLL_INTERVAL,
        timeout: int = DEFAULT_POLL_TIMEOUT
    ) -> list[dict]:
        """
        Upload multiple URLs concurrently.
        Each item in urls: {"url": "...", "name": "..."} (name is optional)
        Returns list of final status dicts.
        """
        results = []

        def upload_one(item):
            u    = item.get("url")
            name = item.get("name")
            log.info(f"Starting batch upload: {u}")
            try:
                return self.upload_and_wait(u, name=name, folder=folder,
                                            poll_interval=poll_interval, timeout=timeout)
            except Exception as e:
                log.error(f"Failed: {u} → {e}")
                return {"url": u, "status": "Error", "error": str(e)}

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(upload_one, item): item for item in urls}
            for future in as_completed(futures):
                results.append(future.result())

        return results

# ──────────────────────────────────────────────
# FILE MANAGER
# ──────────────────────────────────────────────

class FileManager(MixdropClient):

    def get_file_info(self, *filerefs: str) -> dict:
        """Get info for up to 50 files at once."""
        if len(filerefs) > 50:
            raise ValueError("Maximum 50 filerefs per request")
        params = [("email", self.email), ("key", self.api_key)]
        for ref in filerefs:
            params.append(("ref[]", ref))
        rate_limiter.wait()
        url = f"{BASE_API}/fileinfo2"
        r = self.session.get(url, params=params, timeout=30)
        r.raise_for_status()
        return r.json()["result"]

    def move_files(self, folder_id: int, *filerefs: str) -> bool:
        """Move up to 100 files to a folder (0 = root)."""
        if len(filerefs) > 100:
            raise ValueError("Maximum 100 filerefs per request")
        params = [("email", self.email), ("key", self.api_key), ("folder", folder_id)]
        for ref in filerefs:
            params.append(("ref[]", ref))
        rate_limiter.wait()
        r = self.session.get(f"{BASE_API}/filemove", params=params, timeout=30)
        r.raise_for_status()
        result = r.json()
        log.info(f"Moved {len(filerefs)} file(s) to folder {folder_id}")
        return result.get("success", False)

    def rename_file(self, fileref: str, new_title: str) -> str:
        """Rename a file. Returns new title."""
        result = self._get("filerename", {"ref": fileref, "title": new_title})
        log.info(f"Renamed {fileref} → {new_title}")
        return result["result"]["title"]

    def duplicate_file(self, fileref: str, folder: int = None) -> str:
        """Duplicate a file. Returns new fileref."""
        params = {"ref": fileref}
        if folder is not None:
            params["folder"] = folder
        result = self._get("fileduplicate", params)
        new_ref = result["result"]["fileref"]
        log.info(f"Duplicated {fileref} → {new_ref}")
        return new_ref

    def get_removed_files(self, page: int = 1) -> dict:
        """Get list of removed files."""
        result = self._get("removed", {"page": page})
        return result

# ──────────────────────────────────────────────
# FOLDER MANAGER
# ──────────────────────────────────────────────

class FolderManager(MixdropClient):

    def list_folder(self, folder_id: int = None, page: int = 1) -> dict:
        """List contents of a folder."""
        params = {"page": page}
        if folder_id is not None:
            params["id"] = folder_id
        result = self._get("folderlist", params)
        return result["result"]

    def create_folder(self, title: str, parent_id: int = None) -> str:
        """Create a folder. Returns new folder id."""
        params = {"title": title}
        if parent_id is not None:
            params["parent"] = parent_id
        result = self._get("foldercreate", params)
        folder_id = result["result"]["id"]
        log.info(f"Created folder '{title}' with id={folder_id}")
        return folder_id

    def rename_folder(self, folder_id: int, new_title: str) -> str:
        """Rename a folder. Returns new title."""
        result = self._get("folderrename", {"id": folder_id, "title": new_title})
        log.info(f"Renamed folder {folder_id} → {new_title}")
        return result["result"].get("tile", new_title)

    def list_all_pages(self, folder_id: int = None) -> dict:
        """Fetch all pages of a folder and combine results."""
        first = self.list_folder(folder_id, page=1)
        total_pages = first.get("pages", 1) if isinstance(first, dict) else 1
        all_files   = first.get("files", [])
        all_folders = first.get("folders", [])

        for page in range(2, total_pages + 1):
            data = self.list_folder(folder_id, page=page)
            all_files   += data.get("files", [])
            all_folders += data.get("folders", [])

        return {"folders": all_folders, "files": all_files, "total_pages": total_pages}

# ──────────────────────────────────────────────
# ALL-IN-ONE MANAGER
# ──────────────────────────────────────────────

class MixdropManager(RemoteUploader, FileManager, FolderManager):
    """Combined client with all Mixdrop API capabilities."""
    pass

# ──────────────────────────────────────────────
# HELPERS / PRETTY PRINT
# ──────────────────────────────────────────────

def print_json(data):
    print(json.dumps(data, indent=2))

def default_progress(upload_id, state, progress):
    bar_len = 30
    filled  = int(bar_len * int(progress) / 100)
    bar     = "█" * filled + "░" * (bar_len - filled)
    print(f"\r[{bar}] {progress}% — {state}", end="", flush=True)
    if state == "Complete":
        print()

# ──────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────

def build_cli():
    parser = argparse.ArgumentParser(
        description="Mixdrop Advanced Remote Upload CLI",
        formatter_class=argparse.RawTextHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # remote-upload
    ru = sub.add_parser("remote-upload", help="Upload a file from a URL")
    ru.add_argument("url", help="URL to upload")
    ru.add_argument("--name", help="Override filename")
    ru.add_argument("--folder", type=int, help="Target folder id")
    ru.add_argument("--no-wait", action="store_true", help="Don't wait for completion")
    ru.add_argument("--timeout", type=int, default=DEFAULT_POLL_TIMEOUT)
    ru.add_argument("--interval", type=int, default=DEFAULT_POLL_INTERVAL)

    # batch-upload
    bu = sub.add_parser("batch-upload", help="Upload multiple URLs from a JSON file")
    bu.add_argument("json_file", help='JSON file: [{"url":"...","name":"..."},...]')
    bu.add_argument("--folder", type=int, help="Target folder id")
    bu.add_argument("--workers", type=int, default=5)

    # file-info
    fi = sub.add_parser("file-info", help="Get file info")
    fi.add_argument("refs", nargs="+", help="File refs (max 50)")

    # move
    mv = sub.add_parser("move", help="Move files to a folder")
    mv.add_argument("folder", type=int, help="Target folder id (0=root)")
    mv.add_argument("refs", nargs="+")

    # rename-file
    rf = sub.add_parser("rename-file", help="Rename a file")
    rf.add_argument("ref", help="File ref")
    rf.add_argument("title", help="New title")

    # duplicate
    dp = sub.add_parser("duplicate", help="Duplicate a file")
    dp.add_argument("ref")
    dp.add_argument("--folder", type=int)

    # removed
    sub.add_parser("removed", help="List removed files")

    # folder-list
    fl = sub.add_parser("folder-list", help="List folder contents")
    fl.add_argument("--id", type=int, help="Folder id (omit for root)")
    fl.add_argument("--all-pages", action="store_true")

    # folder-create
    fc = sub.add_parser("folder-create", help="Create a folder")
    fc.add_argument("title")
    fc.add_argument("--parent", type=int)

    # folder-rename
    fr = sub.add_parser("folder-rename", help="Rename a folder")
    fr.add_argument("id", type=int)
    fr.add_argument("title")

    return parser


def run_cli():
    parser = build_cli()
    args   = parser.parse_args()
    mx     = MixdropManager()

    if args.command == "remote-upload":
        if args.no_wait:
            result = mx.add_remote_upload(args.url, name=args.name, folder=args.folder)
        else:
            result = mx.upload_and_wait(
                args.url, name=args.name, folder=args.folder,
                poll_interval=args.interval, timeout=args.timeout,
                progress_callback=default_progress
            )
        print_json(result)

    elif args.command == "batch-upload":
        with open(args.json_file) as f:
            urls = json.load(f)
        results = mx.batch_upload(urls, folder=args.folder, max_workers=args.workers)
        print_json(results)

    elif args.command == "file-info":
        print_json(mx.get_file_info(*args.refs))

    elif args.command == "move":
        mx.move_files(args.folder, *args.refs)

    elif args.command == "rename-file":
        print(mx.rename_file(args.ref, args.title))

    elif args.command == "duplicate":
        print(mx.duplicate_file(args.ref, folder=args.folder))

    elif args.command == "removed":
        print_json(mx.get_removed_files())

    elif args.command == "folder-list":
        if args.all_pages:
            print_json(mx.list_all_pages(folder_id=args.id))
        else:
            print_json(mx.list_folder(folder_id=args.id))

    elif args.command == "folder-create":
        print(mx.create_folder(args.title, parent_id=args.parent))

    elif args.command == "folder-rename":
        print(mx.rename_folder(args.id, args.title))


# ──────────────────────────────────────────────
# QUICK DEMO (when run directly)
# ──────────────────────────────────────────────

def demo():
    mx = MixdropManager()

    print("=" * 55)
    print("  MIXDROP API DEMO")
    print("=" * 55)

    # 1. Create a folder
    print("\n[1] Creating folder 'TestUploads'...")
    folder_id = mx.create_folder("TestUploads")
    print(f"    → Folder created: id={folder_id}")

    # 2. Queue a remote upload (no wait)
    test_url = "https://speed.hetzner.de/100MB.bin"
    print(f"\n[2] Queuing remote upload: {test_url}")
    info = mx.add_remote_upload(test_url, name="hetzner_100mb.bin", folder=int(folder_id))
    print(f"    → Queued: id={info['id']}")

    # 3. Poll status once
    print(f"\n[3] Checking status of id={info['id']}...")
    status = mx.get_remote_status(info["id"])
    print(f"    → {status}")

    # 4. List root folder
    print("\n[4] Listing root folder (page 1)...")
    contents = mx.list_folder()
    print(f"    → {len(contents.get('folders', []))} folder(s), {len(contents.get('files', []))} file(s)")

    print("\n✅ Demo complete. Run with --help for full CLI usage.\n")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        run_cli()
    else:
        demo()