"""
Main Web Application
Orchestrates Authentication, File System, and MySQL services.
"""
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash, Response
import requests
import os
import functools

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-web-secret-key')
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024 * 1024  # 2GB max upload

AUTH_URL = os.environ.get('AUTH_SERVICE_URL', 'http://localhost:5001')
FILE_URL = os.environ.get('FILE_SERVICE_URL', 'http://localhost:5002')
MYSQL_URL = os.environ.get('MYSQL_SERVICE_URL', 'http://localhost:5003')

# ─── Helpers ──────────────────────────────────────────────────────────────────

def auth_required(f):
    @functools.wraps(f)
    def decorated(*args, **kwargs):
        token = session.get('token')
        if not token:
            return redirect(url_for('login'))
        try:
            resp = requests.post(f'{AUTH_URL}/validate', json={'token': token}, timeout=5)
            if not resp.ok or not resp.json().get('valid'):
                session.clear()
                return redirect(url_for('login'))
            # Refresh user info in session
            data = resp.json()
            session['user_id'] = data['user_id']
            session['username'] = data['username']
        except Exception:
            flash('Authentication service unavailable', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def get_current_user():
    return {'id': session.get('user_id'), 'username': session.get('username')}

# ─── Auth Routes ──────────────────────────────────────────────────────────────

@app.route('/')
def index():
    if session.get('token'):
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if session.get('token'):
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        try:
            resp = requests.post(f'{AUTH_URL}/register', json={
                'username': request.form['username'],
                'email': request.form['email'],
                'password': request.form['password']
            }, timeout=5)
            data = resp.json()
            if resp.ok:
                session['token'] = data['token']
                session['username'] = data['username']
                session['user_id'] = None  # Will be set on next validate
                flash(f'Welcome, {data["username"]}! Account created.', 'success')
                return redirect(url_for('dashboard'))
            else:
                flash(data.get('error', 'Registration failed'), 'error')
        except Exception as e:
            flash('Auth service unavailable. Try again later.', 'error')
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if session.get('token'):
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        try:
            resp = requests.post(f'{AUTH_URL}/login', json={
                'username': request.form['username'],
                'password': request.form['password']
            }, timeout=5)
            data = resp.json()
            if resp.ok:
                session['token'] = data['token']
                session['username'] = data['username']
                session['user_id'] = data['user_id']
                flash(f'Welcome back, {data["username"]}!', 'success')
                return redirect(url_for('dashboard'))
            else:
                flash(data.get('error', 'Login failed'), 'error')
        except Exception:
            flash('Auth service unavailable. Try again later.', 'error')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully.', 'info')
    return redirect(url_for('login'))

# ─── App Routes ───────────────────────────────────────────────────────────────

@app.route('/dashboard')
@auth_required
def dashboard():
    user = get_current_user()
    try:
        resp = requests.get(f'{MYSQL_URL}/videos', timeout=5)
        videos = resp.json().get('videos', []) if resp.ok else []
    except Exception:
        videos = []
        flash('Could not load videos from database.', 'error')
    return render_template('dashboard.html', user=user, videos=videos)

@app.route('/upload', methods=['GET', 'POST'])
@auth_required
def upload():
    user = get_current_user()
    if request.method == 'POST':
        if 'video' not in request.files:
            flash('No video file selected.', 'error')
            return redirect(request.url)

        video_file = request.files['video']
        title = request.form.get('title', '').strip() or video_file.filename

        if video_file.filename == '':
            flash('No file selected.', 'error')
            return redirect(request.url)

        # Step 1: Upload file to File System Service
        try:
            file_resp = requests.post(
                f'{FILE_URL}/upload',
                files={'file': (video_file.filename, video_file.stream, video_file.content_type)},
                timeout=300
            )
        except Exception as e:
            flash(f'File service error: {str(e)}', 'error')
            return redirect(request.url)

        if not file_resp.ok:
            flash(f'File upload failed: {file_resp.json().get("error", "Unknown error")}', 'error')
            return redirect(request.url)

        file_data = file_resp.json()

        # Step 2: Save metadata to MySQL Service
        try:
            db_resp = requests.post(f'{MYSQL_URL}/videos', json={
                'title': title,
                'filename': file_data['filename'],
                'file_path': file_data['file_path'],
                'file_size': file_data.get('file_size'),
                'content_type': file_data.get('content_type'),
                'uploaded_by': user['id']
            }, timeout=5)
        except Exception as e:
            flash(f'Database service error: {str(e)}', 'error')
            return redirect(request.url)

        if not db_resp.ok:
            flash(f'Metadata save failed: {db_resp.json().get("error", "Unknown error")}', 'error')
            return redirect(request.url)

        flash(f'"{title}" uploaded successfully!', 'success')
        return redirect(url_for('dashboard'))

    return render_template('upload.html', user=user)

@app.route('/watch/<int:video_id>')
@auth_required
def watch(video_id):
    user = get_current_user()
    try:
        resp = requests.get(f'{MYSQL_URL}/videos/{video_id}', timeout=5)
        if not resp.ok:
            flash('Video not found.', 'error')
            return redirect(url_for('dashboard'))
        video = resp.json()
    except Exception:
        flash('Database service unavailable.', 'error')
        return redirect(url_for('dashboard'))
    return render_template('watch.html', user=user, video=video)

@app.route('/stream/<filename>')
@auth_required
def stream(filename):
    """Proxy video stream from file service."""
    token = session.get('token')
    try:
        file_resp = requests.get(
            f'{FILE_URL}/stream/{filename}',
            stream=True,
            timeout=30
        )
        if not file_resp.ok:
            return 'Video not found', 404

        def generate():
            for chunk in file_resp.iter_content(chunk_size=8192):
                yield chunk

        return Response(
            generate(),
            content_type=file_resp.headers.get('Content-Type', 'video/mp4'),
            headers={
                'Accept-Ranges': 'bytes',
                'Content-Length': file_resp.headers.get('Content-Length', ''),
            }
        )
    except Exception as e:
        return str(e), 500

@app.route('/delete/<int:video_id>', methods=['POST'])
@auth_required
def delete_video(video_id):
    user = get_current_user()
    try:
        # Get video info first
        resp = requests.get(f'{MYSQL_URL}/videos/{video_id}', timeout=5)
        if not resp.ok:
            flash('Video not found.', 'error')
            return redirect(url_for('dashboard'))
        video = resp.json()

        # Check ownership
        if video['uploaded_by'] != user['id']:
            flash('You can only delete your own videos.', 'error')
            return redirect(url_for('dashboard'))

        # Delete from file service
        requests.delete(f'{FILE_URL}/delete/{video["filename"]}', timeout=5)

        # Delete from DB
        requests.delete(f'{MYSQL_URL}/videos/{video_id}', timeout=5)

        flash(f'"{video["title"]}" deleted.', 'success')
    except Exception as e:
        flash(f'Delete failed: {str(e)}', 'error')
    return redirect(url_for('dashboard'))

@app.route('/health')
def health():
    services = {}
    for name, url in [('auth', AUTH_URL), ('file', FILE_URL), ('mysql', MYSQL_URL)]:
        try:
            r = requests.get(f'{url}/health', timeout=3)
            services[name] = {'status': 'ok' if r.ok else 'error', 'code': r.status_code}
        except Exception as e:
            services[name] = {'status': 'unreachable', 'error': str(e)}
    return jsonify({'web_app': 'ok', 'services': services})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
