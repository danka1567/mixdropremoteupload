# Mixdrop Video Downloader, Converter & Uploader

This tool downloads video streams (`.m3u8`, `.ts`, `.mp4`, or any web video stream), converts/remuxes them into `.mp4` using `yt-dlp` & `ffmpeg`, and uploads them directly to Mixdrop via the Mixdrop API.

## Structure

```
├── .github/workflows/
│   └── video_mixdrop_uploader.yml   # GitHub Actions Workflow (workflow_dispatch)
└── mixdropremoteupload/
    ├── process_and_upload.py        # Core processing & API upload script
    ├── mixdrop.py                   # Mixdrop API SDK
    └── README.md                    # Documentation
```

## GitHub Actions Setup

1. **Add Repository Secrets:**
   - Go to your repository **Settings** → **Secrets and variables** → **Actions**.
   - Add:
     - `MIXDROP_EMAIL`: Your Mixdrop account email
     - `MIXDROP_API_KEY`: Your Mixdrop API key

2. **Trigger via GitHub Actions:**
   - Go to the **Actions** tab.
   - Select **Video Processor & Mixdrop Uploader**.
   - Click **Run workflow** and provide:
     - `video_url`: Any `.m3u8`, `.ts`, or `.mp4` link.
     - `output_filename`: Desired output filename (without `.mp4`).
     - `upload_mode`: `local` (Download + convert to MP4 on runner + upload file) or `remote` (Mixdrop server remote download).
     - `folder_id`: *(Optional)* Target folder ID in Mixdrop.
