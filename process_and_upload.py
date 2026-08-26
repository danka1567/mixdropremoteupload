import os
import sys
import subprocess
import time
import requests
import shutil

# Mixdrop Credentials
EMAIL = os.getenv("MIXDROP_EMAIL") or "narutoanimeinspirationquote@gmail.com"
API_KEY = os.getenv("MIXDROP_API_KEY") or "FMMwujbTx0Ud3K99DUw"

VIDEO_URL = os.getenv("VIDEO_URL")
OUTPUT_NAME = os.getenv("OUTPUT_FILENAME") or "video"
UPLOAD_MODE = os.getenv("UPLOAD_MODE", "local")
FOLDER_ID = os.getenv("FOLDER_ID")
CUSTOM_HEADERS = os.getenv("CUSTOM_HEADERS", "")

BASE_API = "https://api.mixdrop.ag"
UPLOAD_API = "https://ul.mixdrop.ag/api"

if not VIDEO_URL:
    print("❌ Error: VIDEO_URL input is required.")
    sys.exit(1)

sanitized_name = "".join([c for c in OUTPUT_NAME if c.isalnum() or c in ("-", "_", " ")]).strip() or "video"
output_file = f"{sanitized_name}.mp4"


def download_and_convert(url: str, output_path: str):
    """
    Max-Speed Video Downloader & Converter:
    1. Multi-threaded aria2c (16 parallel connections per file)
    2. Multi-fragment HLS download (16 concurrent TS segments simultaneously)
    3. Lossless FFmpeg stream remuxing (faststart & zero CPU loss)
    """
    print(f"🚀 [MAX-SPEED] Starting download for: {url}")
    user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

    # Step 1: High-Speed yt-dlp + aria2c multi-connection download
    ytdlp_cmd = [
        "yt-dlp",
        "--no-playlist",
        "--user-agent", user_agent,
        "--concurrent-fragments", "16",       # 16 TS segments downloaded simultaneously
        "--buffer-size", "16M",               # Large RAM buffer
        "--http-chunk-size", "10M",
        "--retries", "10",
        "--fragment-retries", "10",
        "--merge-output-format", "mp4",
        "--recode-video", "mp4",
        "-o", output_path,
        url
    ]

    # Check if aria2c is installed on runner for 16x multi-connection acceleration
    if shutil.which("aria2c"):
        print("⚡ aria2c detected: enabling 16-connection multi-part downloader.")
        ytdlp_cmd.extend([
            "--downloader", "aria2c",
            "--downloader-args", "aria2c:-x 16 -s 16 -k 1M --file-allocation=none --summary-interval=2"
        ])

    if CUSTOM_HEADERS:
        for header in CUSTOM_HEADERS.splitlines():
            if header.strip():
                ytdlp_cmd.extend(["--add-header", header.strip()])

    start_time = time.time()
    print("▶ Running optimized yt-dlp...")
    res = subprocess.run(ytdlp_cmd)
    if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
        elapsed = time.time() - start_time
        size_mb = os.path.getsize(output_path) / (1024 * 1024)
        print(f"✅ Download completed in {elapsed:.2f}s | Size: {size_mb:.2f} MB ({size_mb / max(elapsed, 0.1):.2f} MB/s)")
        return

    print("⚠️ yt-dlp multi-fragment did not finish cleanly. Trying Ultra-Fast FFmpeg stream copy...")

    # Step 2: FFmpeg fast lossless remux
    ffmpeg_copy_cmd = [
        "ffmpeg",
        "-y",
        "-user_agent", user_agent,
        "-i", url,
        "-c", "copy",
        "-bsf:a", "aac_adtstoasc",
        "-movflags", "+faststart",
        output_path
    ]

    start_time = time.time()
    print("▶ Running FFmpeg direct stream copy...")
    res = subprocess.run(ffmpeg_copy_cmd)
    if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
        elapsed = time.time() - start_time
        size_mb = os.path.getsize(output_path) / (1024 * 1024)
        print(f"✅ FFmpeg stream copy completed in {elapsed:.2f}s | Size: {size_mb:.2f} MB")
        return

    print("⚠️ Stream copy failed. Trying FFmpeg multi-threaded re-encode...")

    # Step 3: FFmpeg high-speed re-encode fallback
    ffmpeg_encode_cmd = [
        "ffmpeg",
        "-y",
        "-user_agent", user_agent,
        "-i", url,
        "-c:v", "libx264",
        "-preset", "ultrafast",               # Ultrafast preset for maximum FPS conversion
        "-crf", "22",
        "-c:a", "aac",
        "-b:a", "128k",
        "-movflags", "+faststart",
        output_path
    ]

    print("▶ Running FFmpeg ultrafast re-encode...")
    res = subprocess.run(ffmpeg_encode_cmd)
    if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
        print(f"✅ FFmpeg full re-encode successful -> {output_path}")
        return

    print("❌ All download/conversion methods failed.")
    sys.exit(1)


def upload_local_file(file_path: str, folder_id: str = None):
    """Uploads the local MP4 file directly to Mixdrop API."""
    file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
    print(f"🚀 [UPLOAD] Uploading {file_path} ({file_size_mb:.2f} MB) to Mixdrop API...")

    data = {
        "email": EMAIL,
        "key": API_KEY
    }
    if folder_id:
        data["folder"] = folder_id

    start_time = time.time()
    with open(file_path, "rb") as f:
        files = {"file": (os.path.basename(file_path), f, "video/mp4")}
        r = requests.post(UPLOAD_API, data=data, files=files, timeout=1200)

    elapsed = time.time() - start_time
    try:
        res = r.json()
        if res.get("success"):
            file_info = res.get("result", {})
            print("==========================================")
            print(f"🎉 Mixdrop Upload Finished in {elapsed:.2f}s ({file_size_mb / max(elapsed, 0.1):.2f} MB/s)")
            print(f"File Ref: {file_info.get('fileref')}")
            print(f"Mixdrop URL: https://mixdrop.ag/f/{file_info.get('fileref')}")
            print("==========================================")
        else:
            print(f"❌ Upload failed: {res}")
            sys.exit(1)
    except Exception as e:
        print(f"❌ Error parsing response: {e} | Raw: {r.text}")
        sys.exit(1)


def upload_remote_url(url: str, name: str, folder_id: str = None):
    """Triggers Mixdrop Remote Upload API and polls for status."""
    print(f"🌐 Triggering Mixdrop Remote Upload for URL: {url}")
    params = {
        "email": EMAIL,
        "key": API_KEY,
        "url": url,
        "name": f"{name}.mp4"
    }
    if folder_id:
        params["folder"] = folder_id

    r = requests.get(f"{BASE_API}/remoteupload", params=params, timeout=30)
    res = r.json()

    if not res.get("success"):
        print(f"❌ Remote upload submission failed: {res}")
        sys.exit(1)

    upload_id = res["result"]["id"]
    print(f"⏳ Remote upload queued with ID: {upload_id}. Polling status...")

    while True:
        status_req = requests.get(f"{BASE_API}/remotestatus", params={"email": EMAIL, "key": API_KEY, "id": upload_id})
        status_data = status_req.json().get("result", {})
        state = status_data.get("status", "")
        progress = status_data.get("progress", "0")
        print(f"Status: {state} | Progress: {progress}%")

        if state == "Complete":
            print("==========================================")
            print("🎉 Remote upload completed!")
            print(f"File Ref: {status_data.get('fileref')}")
            print(f"Mixdrop URL: {status_data.get('url', 'https://mixdrop.ag/f/' + status_data.get('fileref', ''))}")
            print("==========================================")
            break
        elif state == "Error":
            print(f"❌ Remote upload error: {status_data.get('error')}")
            sys.exit(1)

        time.sleep(5)


if __name__ == "__main__":
    if UPLOAD_MODE == "remote":
        upload_remote_url(VIDEO_URL, sanitized_name, FOLDER_ID)
    else:
        download_and_convert(VIDEO_URL, output_file)
        if os.path.exists(output_file) and os.path.getsize(output_file) > 0:
            upload_local_file(output_file, FOLDER_ID)
        else:
            print("❌ Converted MP4 file was not found or is empty.")
            sys.exit(1)
