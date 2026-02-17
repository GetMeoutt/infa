"""
File System Microservice
Handles writing and reading video files to/from local storage.
Can be extended to support AWS S3 or other cloud storage.
"""
from flask import Flask, request, jsonify, send_file, abort
import os
import uuid
from pathlib import Path
from werkzeug.utils import secure_filename

app = Flask(__name__)
STORAGE_DIR = os.environ.get('STORAGE_DIR', '/app/storage')
Path(STORAGE_DIR).mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {'mp4', 'avi', 'mov', 'mkv', 'webm', 'flv', 'wmv', 'm4v'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok', 'service': 'file_system', 'storage_dir': STORAGE_DIR})

@app.route('/upload', methods=['POST'])
def upload_file():
    """Upload a video file to storage."""
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    if not allowed_file(file.filename):
        return jsonify({'error': f'File type not allowed. Allowed: {", ".join(ALLOWED_EXTENSIONS)}'}), 400

    original_filename = secure_filename(file.filename)
    ext = original_filename.rsplit('.', 1)[1].lower()
    unique_filename = f"{uuid.uuid4().hex}.{ext}"
    file_path = os.path.join(STORAGE_DIR, unique_filename)

    file.save(file_path)
    file_size = os.path.getsize(file_path)

    return jsonify({
        'message': 'File uploaded successfully',
        'filename': unique_filename,
        'original_filename': original_filename,
        'file_path': file_path,
        'file_size': file_size,
        'content_type': file.content_type or f'video/{ext}'
    }), 201

@app.route('/stream/<filename>', methods=['GET'])
def stream_file(filename):
    """Stream a video file."""
    safe_filename = secure_filename(filename)
    file_path = os.path.join(STORAGE_DIR, safe_filename)

    if not os.path.exists(file_path):
        abort(404)

    ext = safe_filename.rsplit('.', 1)[-1].lower()
    mime_map = {
        'mp4': 'video/mp4', 'avi': 'video/x-msvideo',
        'mov': 'video/quicktime', 'mkv': 'video/x-matroska',
        'webm': 'video/webm', 'flv': 'video/x-flv',
        'wmv': 'video/x-ms-wmv', 'm4v': 'video/mp4'
    }
    mimetype = mime_map.get(ext, 'video/mp4')

    return send_file(file_path, mimetype=mimetype, conditional=True)

@app.route('/delete/<filename>', methods=['DELETE'])
def delete_file(filename):
    """Delete a video file from storage."""
    safe_filename = secure_filename(filename)
    file_path = os.path.join(STORAGE_DIR, safe_filename)

    if not os.path.exists(file_path):
        return jsonify({'error': 'File not found'}), 404

    os.remove(file_path)
    return jsonify({'message': 'File deleted successfully'})

@app.route('/list', methods=['GET'])
def list_files():
    """List all files in storage."""
    files = []
    for f in os.listdir(STORAGE_DIR):
        fp = os.path.join(STORAGE_DIR, f)
        if os.path.isfile(fp):
            files.append({'filename': f, 'size': os.path.getsize(fp)})
    return jsonify({'files': files, 'count': len(files)})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5002, debug=False)
