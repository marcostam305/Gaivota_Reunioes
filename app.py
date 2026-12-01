import os
import secrets
import uuid
from datetime import datetime
from pathlib import Path

from flask import (
    Flask, abort, jsonify, redirect, render_template, request, send_file,
    session, url_for,
)
from flask_socketio import SocketIO, emit, join_room, send
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
ALLOWED_EXTENSIONS = {
    'pdf', 'png', 'jpg', 'jpeg', 'gif', 'webp', 'txt', 'csv', 'doc', 'docx',
    'xls', 'xlsx', 'ppt', 'pptx', 'odt', 'ods', 'zip',
}

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or 'dev-only-change-this-secret-before-deployment'
app.config['SQLALCHEMY_DATABASE_URI'] = f"sqlite:///{(BASE_DIR / 'instance' / 'database.db').as_posix()}"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024
app.config['UPLOAD_FOLDER'] = str(BASE_DIR / 'instance' / 'uploads')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Do not delete the database at startup: it contains users, meetings and shared-file records.
db = SQLAlchemy(app)
socketio = SocketIO(app)  # Same-origin by default; do not allow arbitrary origins.


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)


class Meeting(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    room_code = db.Column(db.String(50), unique=True, nullable=False)
    scheduled_time = db.Column(db.DateTime, nullable=False)
    owner = db.Column(db.String(80), nullable=False)


class Feedback(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_code = db.Column(db.String(50), nullable=False)
    message = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


class SharedFile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_code = db.Column(db.String(50), nullable=False)
    filename = db.Column(db.String(200), nullable=False)
    original_name = db.Column(db.String(200), nullable=False)
    sender = db.Column(db.String(80), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


with app.app_context():
    db.create_all()
    # Optional one-time admin bootstrap; never create a known default password.
    admin_password = os.environ.get('ADMIN_PASSWORD')
    admin_user = User.query.filter_by(username='admin').first()
    if admin_password:
        if admin_user:
            admin_user.password = generate_password_hash(admin_password)
        else:
            db.session.add(User(username='admin', password=generate_password_hash(admin_password)))
        db.session.commit()
    elif admin_user and check_password_hash(admin_user.password, '123'):
        # Disable the known password from the original prototype on existing databases.
        admin_user.password = generate_password_hash(secrets.token_urlsafe(32))
        db.session.commit()
        app.logger.warning('Senha padrão do admin desativada. Configure ADMIN_PASSWORD para definir uma nova.')


def authenticated_user():
    return session.get('user')


def get_room(room_code):
    return Meeting.query.filter_by(room_code=room_code).first()


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        action = request.form.get('action')
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not username or not password or len(username) > 80:
            error = 'Preencha os campos corretamente.'
        else:
            user = User.query.filter_by(username=username).first()
            if action == 'register':
                if username.lower() == 'admin' and not user:
                    error = 'A conta admin só pode ser criada pelo administrador do sistema.'
                elif user:
                    error = 'Este nome de usuário já existe.'
                else:
                    new_user = User(username=username, password=generate_password_hash(password))
                    db.session.add(new_user)
                    db.session.commit()
                    session.clear()
                    session['user'] = username
                    return redirect(url_for('index'))
            elif action == 'login':
                if user and check_password_hash(user.password, password):
                    session.clear()
                    session['user'] = username
                    return redirect(url_for('index'))
                error = 'Usuário ou senha incorretos.'
    return render_template('login.html', error=error)


@app.route('/logout', methods=['GET', 'POST'])
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.route('/')
def index():
    if not authenticated_user():
        return redirect(url_for('login'))
    meetings = Meeting.query.order_by(Meeting.scheduled_time).all()
    return render_template('index.html', meetings=meetings, current_user=authenticated_user())


@app.route('/create_meeting', methods=['POST'])
def create_meeting():
    owner = authenticated_user()
    if not owner:
        return redirect(url_for('login'))
    title = request.form.get('title', '').strip()
    room_code = request.form.get('room_code', '').strip()
    scheduled_time_str = request.form.get('scheduled_time', '')
    if not title or len(title) > 100 or not room_code or len(room_code) > 50:
        abort(400, 'Título ou código de sala inválido.')
    if Meeting.query.filter_by(room_code=room_code).first():
        abort(400, 'Este código de sala já está em uso.')
    try:
        scheduled_time = datetime.strptime(scheduled_time_str, '%Y-%m-%dT%H:%M')
    except (TypeError, ValueError):
        abort(400, 'Data e hora inválidas.')
    db.session.add(Meeting(title=title, room_code=room_code, scheduled_time=scheduled_time, owner=owner))
    db.session.commit()
    return redirect(url_for('index'))


@app.route('/delete_meeting/<int:meeting_id>', methods=['POST'])
def delete_meeting(meeting_id):
    current_user = authenticated_user()
    if not current_user:
        return redirect(url_for('login'))
    meeting = Meeting.query.get_or_404(meeting_id)
    if current_user == 'admin' or meeting.owner == current_user:
        db.session.delete(meeting)
        db.session.commit()
    return redirect(url_for('index'))


@app.route('/room/<room_code>')
def room(room_code):
    if not authenticated_user():
        return redirect(url_for('login'))
    meeting = get_room(room_code)
    if not meeting:
        abort(404)
    files = SharedFile.query.filter_by(room_code=room_code).order_by(SharedFile.timestamp.desc()).all()
    feedbacks = Feedback.query.filter_by(room_code=room_code).order_by(Feedback.timestamp.desc()).all()
    return render_template('room.html', meeting=meeting, files=files, feedbacks=feedbacks, current_user=authenticated_user())


@app.route('/upload/<room_code>', methods=['POST'])
def upload_file(room_code):
    sender = authenticated_user()
    if not sender:
        return jsonify({'error': 'Não autorizado'}), 401
    if not get_room(room_code):
        return jsonify({'error': 'Sala não encontrada'}), 404
    file = request.files.get('file')
    if not file or not file.filename:
        return jsonify({'error': 'Nenhum arquivo enviado'}), 400
    original_name = secure_filename(file.filename)[:200]
    if not original_name or not allowed_file(original_name):
        return jsonify({'error': 'Tipo de arquivo não permitido'}), 400
    extension = original_name.rsplit('.', 1)[1].lower()
    unique_name = f'{uuid.uuid4().hex}.{extension}'
    file.save(os.path.join(app.config['UPLOAD_FOLDER'], unique_name))
    new_file = SharedFile(room_code=room_code, filename=unique_name, original_name=original_name, sender=sender)
    db.session.add(new_file)
    db.session.commit()
    socketio.emit('new_file', {
        'original_name': original_name,
        'sender': sender,
        'url': url_for('download_file', file_id=new_file.id),
    }, room=room_code)
    return jsonify({'success': True})


@app.route('/download/<int:file_id>')
def download_file(file_id):
    if not authenticated_user():
        abort(401)
    shared_file = SharedFile.query.get_or_404(file_id)
    # Preserve access to older files stored under static/uploads.
    new_path = os.path.join(app.config['UPLOAD_FOLDER'], shared_file.filename)
    old_path = os.path.join(app.static_folder, 'uploads', shared_file.filename)
    path = new_path if os.path.isfile(new_path) else old_path
    if not os.path.isfile(path):
        abort(404)
    return send_file(path, as_attachment=True, download_name=shared_file.original_name)


@socketio.on('connect')
def on_connect(auth=None):
    username = authenticated_user()
    if not username:
        return False
    join_room(f'user:{username}')


@socketio.on('join')
def on_join(data):
    username = authenticated_user()
    room_code = (data or {}).get('room')
    if not username or not isinstance(room_code, str) or not get_room(room_code):
        return
    join_room(room_code)
    send({'msg': f'{username} entrou na sala.', 'user': 'Sistema'}, room=room_code)


@socketio.on('text_message')
def handle_message(data):
    username = authenticated_user()
    data = data or {}
    room_code = data.get('room')
    message = data.get('msg')
    if (not username or not isinstance(room_code, str) or not get_room(room_code)
            or not isinstance(message, str) or not message.strip()):
        return
    send({'msg': message.strip()[:2000], 'user': username}, room=room_code)


@socketio.on('send_feedback')
def handle_feedback(data):
    username = authenticated_user()
    data = data or {}
    room_code = data.get('room')
    feedback_text = data.get('feedback')
    meeting = get_room(room_code) if isinstance(room_code, str) else None
    if (not username or not meeting or not isinstance(feedback_text, str)
            or not feedback_text.strip()):
        return
    new_fb = Feedback(room_code=room_code, message=feedback_text.strip()[:5000])
    db.session.add(new_fb)
    db.session.commit()
    # Send only to the meeting owner, not to every participant in the room.
    socketio.emit('new_private_feedback', {
        'message': new_fb.message,
        'time': new_fb.timestamp.strftime('%H:%M'),
    }, room=f'user:{meeting.owner}')


if __name__ == '__main__':
    socketio.run(
        app,
        debug=os.environ.get('FLASK_DEBUG', '').lower() == 'true',
        port=int(os.environ.get('PORT', '5000')),
    )
