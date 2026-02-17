"""
MySQL API Microservice
REST interface for video metadata stored in MySQL.
"""
from flask import Flask, request, jsonify
import mysql.connector
import os

app = Flask(__name__)

def get_db():
    return mysql.connector.connect(
        host=os.environ.get('MYSQL_HOST', 'localhost'),
        port=int(os.environ.get('MYSQL_PORT', 3306)),
        database=os.environ.get('MYSQL_DB', 'videodb'),
        user=os.environ.get('MYSQL_USER', 'root'),
        password=os.environ.get('MYSQL_PASSWORD', '')
    )

@app.route('/health', methods=['GET'])
def health():
    try:
        conn = get_db()
        conn.close()
        return jsonify({'status': 'ok', 'service': 'mysql_api', 'db': 'connected'})
    except Exception as e:
        return jsonify({'status': 'error', 'error': str(e)}), 500

# ─── Video CRUD ───────────────────────────────────────────────────────────────

@app.route('/videos', methods=['GET'])
def list_videos():
    """Get all videos, optionally filtered by user."""
    user_id = request.args.get('user_id')
    try:
        conn = get_db()
        cursor = conn.cursor(dictionary=True)
        if user_id:
            cursor.execute(
                '''SELECT v.*, u.username FROM videos v
                   JOIN users u ON v.uploaded_by = u.id
                   WHERE v.uploaded_by = %s ORDER BY v.uploaded_at DESC''',
                (user_id,)
            )
        else:
            cursor.execute(
                '''SELECT v.*, u.username FROM videos v
                   JOIN users u ON v.uploaded_by = u.id
                   ORDER BY v.uploaded_at DESC'''
            )
        videos = cursor.fetchall()
        # Convert datetime to string
        for v in videos:
            if v.get('uploaded_at'):
                v['uploaded_at'] = v['uploaded_at'].isoformat()
        cursor.close()
        conn.close()
        return jsonify({'videos': videos, 'count': len(videos)})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/videos/<int:video_id>', methods=['GET'])
def get_video(video_id):
    try:
        conn = get_db()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            '''SELECT v.*, u.username FROM videos v
               JOIN users u ON v.uploaded_by = u.id
               WHERE v.id = %s''',
            (video_id,)
        )
        video = cursor.fetchone()
        cursor.close()
        conn.close()
        if not video:
            return jsonify({'error': 'Video not found'}), 404
        if video.get('uploaded_at'):
            video['uploaded_at'] = video['uploaded_at'].isoformat()
        return jsonify(video)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/videos', methods=['POST'])
def create_video():
    """Save video metadata."""
    data = request.get_json()
    required = ['title', 'filename', 'file_path', 'uploaded_by']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'{field} is required'}), 400

    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            '''INSERT INTO videos (title, filename, file_path, file_size, content_type, uploaded_by)
               VALUES (%s, %s, %s, %s, %s, %s)''',
            (
                data['title'],
                data['filename'],
                data['file_path'],
                data.get('file_size'),
                data.get('content_type', 'video/mp4'),
                data['uploaded_by']
            )
        )
        conn.commit()
        video_id = cursor.lastrowid
        cursor.close()
        conn.close()
        return jsonify({'message': 'Video metadata saved', 'video_id': video_id}), 201
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/videos/<int:video_id>', methods=['DELETE'])
def delete_video(video_id):
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM videos WHERE id = %s', (video_id,))
        conn.commit()
        affected = cursor.rowcount
        cursor.close()
        conn.close()
        if affected == 0:
            return jsonify({'error': 'Video not found'}), 404
        return jsonify({'message': 'Video deleted'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5003, debug=False)
