import os
import sys
import subprocess
import time
import requests

EMAIL = os.getenv("MIXDROP_EMAIL")
API_KEY = os.getenv("MIXDROP_API_KEY")
VIDEO_URL = os.getenv("VIDEO_URL")
OUTPUT_NAME = os.getenv("OUTPUT_FILENAME") or "video"
UPLOAD_MODE = os.getenv("UPLOAD_MODE", "local")
FOLDER_ID = os.getenv("FOLDER_ID")
CUSTOM_HEADERS = os.getenv("CUSTOM_HEADERS", "")  # e.g., "Referer: https://example.com"

BASE_API = "https://api.mixdrop.ag"
UPLOAD_API = "https://ul.mixdrop.ag/api"

if not EMAIL or not API_KEY:
    print("❌ Error: MIXDROP_EMAIL and MIXDROP_API_KEY environment variables/secrets must be set.")
    sys.exit(1)

if not VIDEO_URL:
    print("❌ Error: VIDEO_URL input is required.")
    sys.exit(1)

sanitized_name = "".join([c for c in OUTPUT_NAME if c.isalnum() or c in ("-", "_", " ")]).strip() or "video"
output_file = f"{sanitized_name}.mp4"


def download_and_convert(url: str, output_path: str):
    """
    Downloads and converts ANY stream or video file:
    - HLS / M3U8 master/media playlists (all bitrates & segments)
    - Transport Streams (.ts)
    - Direct MP4, MKV, WebM, AVI, FLV
    - Protected/fragmented streams via headers (User-Agent, Referer)
    """
    print(f"🎬 Downloading and converting video from: {url}")

    user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

    # Step 1: Attempt using yt-dlp (Robust against HLS/m3u8, chunked streams, rate limits, retries)
    ytdlp_cmd = [
        "yt-dlp",
        "--no-playlist",
        "--user-agent", user_agent,
        "--concurrent-fragments", "5",
        "--retries", "10",
        "--fragment-retries", "10",
        "--merge-output-format", "mp4",
        "--recode-video", "mp4",
        "-o", output_path,
        url
    ]

    if CUSTOM_HEADERS:
        for header in CUSTOM_HEADERS.splitlines():
            if header.strip():
                ytdlp_cmd.extend(["--add-header", header.strip()])

    print("▶ Running yt-dlp...")
    res = subprocess.run(ytdlp_cmd)
    if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
        print(f"✅ Download & conversion successful -> {output_path} ({os.path.getsize(output_path)} bytes)")
        return

    print("⚠️ yt-dlp did not finish cleanly. Trying FFmpeg Stream Remuxing / Direct Transcode...")

    # Step 2: Attempt FFmpeg fast stream copy (lossless remux to MP4)
    ffmpeg_copy_cmd = [
        "ffmpeg",
        "-y",
        "-user_agent", user_agent,
        "-i", url,
        "-c:v", "copy",
        "-c:a", "aac",
        "-bsf:a", "aac_adtstoasc",
        "-movflags", "+faststart",
        output_path
    ]

    print("▶ Running FFmpeg stream copy...")
    res = subprocess.run(ffmpeg_copy_cmd)
    if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
        print(f"✅ FFmpeg stream copy successful -> {output_path} ({os.path.getsize(output_path)} bytes)")
        return

    print("⚠️ Stream copy failed. Trying FFmpeg full re-encode to standard H.264/AAC MP4...")

    # Step 3: Attempt FFmpeg full re-encode (guaranteed MP4 compatibility for any raw codec or corrupted TS)
    ffmpeg_encode_cmd = [
        "ffmpeg",
        "-y",
        "-user_agent", user_agent,
        "-i", url,
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "22",
        "-c:a", "aac",
        "-b:a", "128k",
        "-movflags", "+faststart",
        output_path
    ]

    print("▶ Running FFmpeg re-encode...")
    res = subprocess.run(ffmpeg_encode_cmd)
    if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
        print(f"✅ FFmpeg full re-encode successful -> {output_path} ({os.path.getsize(output_path)} bytes)")
        return

    print("❌ All download/conversion methods failed.")
    sys.exit(1)


def upload_local_file(file_path: str, folder_id: str = None):
    """Uploads the local MP4 file directly to Mixdrop API."""
    print(f"🚀 Uploading {file_path} to Mixdrop...")
    data = {
        "email": EMAIL,
        "key": API_KEY
    }
    if folder_id:
        data["folder"] = folder_id

    file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
    print(f"📦 File Size: {file_size_mb:.2f} MB")

    with open(file_path, "rb") as f:
        files = {"file": (os.path.basename(file_path), f, "video/mp4")}
        r = requests.post(UPLOAD_API, data=data, files=files, timeout=1200)

    try:
        res = r.json()
        if res.get("success"):
            file_info = res.get("result", {})
            print("==========================================")
            print("🎉 Video successfully uploaded to Mixdrop!")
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
