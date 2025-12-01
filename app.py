import os
import logging
import subprocess
import sys
from flask import Flask, request, jsonify, Response, stream_with_context
from flask_cors import CORS
import yt_dlp

app = Flask(__name__)
CORS(app)  # Enable CORS for all routes

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def get_video_info(url):
    """
    Extracts video metadata and available resolutions.
    """
    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
    }
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            
            formats = info.get('formats', [])
            resolutions = set()
            for f in formats:
                if f.get('vcodec') != 'none' and f.get('height'):
                    resolutions.add(f['height'])
            
            sorted_res = sorted(list(resolutions), reverse=True)
            
            options = []
            for res in sorted_res:
                quality_label = "HD"
                if res >= 2160: quality_label = "4K"
                elif res >= 1440: quality_label = "2K"
                elif res >= 1080: quality_label = "FHD"
                elif res < 720: quality_label = "SD"
                
                options.append({
                    'type': 'mp4',
                    'quality': res,
                    'label': f"{res}p {quality_label}"
                })

            return {
                'title': info.get('title', 'Unknown Title'),
                'thumbnail': info.get('thumbnail', ''),
                'duration': info.get('duration', 0),
                'options': options,
                'original_url': url
            }
    except Exception as e:
        logger.error(f"Error extracting info: {str(e)}")
        return None

@app.route('/api/info', methods=['POST'])
def video_info():
    data = request.json
    url = data.get('url')
    if not url: return jsonify({'error': 'URL is required'}), 400
    info = get_video_info(url)
    if not info: return jsonify({'error': 'Failed to fetch video info'}), 500
    return jsonify(info)

@app.route('/api/download', methods=['GET'])
def download_video():
    url = request.args.get('url')
    type_req = request.args.get('type', 'mp4')
    quality = request.args.get('quality')
    
    if not url: return jsonify({'error': 'URL is required'}), 400

    try:
        # 1. Get Title
        with yt_dlp.YoutubeDL({'quiet': True}) as ydl:
            info = ydl.extract_info(url, download=False)
            title = info.get('title', 'video')
            safe_title = "".join([c for c in title if c.isalpha() or c.isdigit() or c==' ']).rstrip()
            
            cmd_args = []
            ext = 'mp4'
            mime = 'video/mp4'

            # 2. Build Command
            if type_req == 'mp3':
                ext = 'mp3'
                mime = 'audio/mpeg'
                cmd_args = [
                    sys.executable, '-m', 'yt_dlp',
                    '--quiet', '--no-warnings',
                    '-x', '--audio-format', 'mp3',
                    '-o', '-',
                    url
                ]
            else:
                ext = 'mp4'
                mime = 'video/mp4'
                
                # --- KEY FIX FOR QUICKTIME ---
                # We prioritize 'avc1' (H.264) codec. 
                # Logic: 
                # 1. Try to find H.264 video at requested height + best audio
                # 2. If not, fallback to ANY video at requested height + best audio
                if quality:
                    req_format = f"bestvideo[height={quality}][vcodec^=avc]+bestaudio/bestvideo[height={quality}]+bestaudio/best"
                else:
                    req_format = "bestvideo[vcodec^=avc]+bestaudio/best[ext=mp4]/best"

                cmd_args = [
                    sys.executable, '-m', 'yt_dlp',
                    '--quiet', '--no-warnings',
                    '-f', req_format,
                    '--merge-output-format', 'mp4',
                    '-o', '-',
                    url
                ]

        filename = f"{safe_title}.{ext}"

        def generate():
            process = subprocess.Popen(cmd_args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            while True:
                chunk = process.stdout.read(4096)
                if not chunk:
                    if process.poll() is not None: break
                    continue
                yield chunk
            
            stderr = process.stderr.read().decode()
            if process.returncode != 0 and stderr:
                logger.error(f"Stream Error: {stderr}")

        return Response(
            stream_with_context(generate()),
            headers={
                "Content-Disposition": f"attachment; filename={filename}",
                "Content-Type": mime,
            }
        )

    except Exception as e:
        logger.error(f"Download Error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/')
def home():
    return "YouTube Downloader API is Running."

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001, debug=True, threaded=True)