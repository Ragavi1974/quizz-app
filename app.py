from functools import wraps
import json
import os
from urllib import error as urllib_error
from urllib import request as urllib_request
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from controller.database import db
from controller.models import User, Role, UserRole, Quiz, Question

app = Flask(__name__)
app.secret_key = "your_secret_key_here"  # required for session
ALLOWED_REGISTRATION_ROLES = {"Student", "Teacher"}

# Initialize DB
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///quiz.db'  # or your DB
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db.init_app(app)

with app.app_context():
    db.create_all()
    # Create default roles if not exist
    if Role.query.count() == 0:
        db.session.add_all([Role(role_name="Admin"), Role(role_name="Student"), Role(role_name="Teacher")])
        db.session.commit()


def login_required(view_func):
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            flash("Please login first", "warning")
            return redirect(url_for('login'))
        return view_func(*args, **kwargs)
    return wrapper


def role_required(required_role):
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(*args, **kwargs):
            if session.get('role') != required_role:
                flash("You do not have permission to access this page", "danger")
                return redirect(url_for('login'))
            return view_func(*args, **kwargs)
        return wrapper
    return decorator


def _extract_openrouter_text(response_data):
    choices = response_data.get("choices", [])
    if not choices:
        return ""

    message = choices[0].get("message", {})
    content = message.get("content", "")
    return content if isinstance(content, str) else ""


def _strip_markdown_json_fence(raw_text):
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1]
    if cleaned.endswith("```"):
        cleaned = cleaned.rsplit("```", 1)[0]
    return cleaned.strip()


def generate_questions_with_ai(topic, teacher_instruction, question_count, difficulty):
    api_key = os.getenv("OPENROUTER_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENROUTER_API_KEY is missing. Set it in your environment.")

    model_name = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
    prompt = f"""
You are a quiz generator.
Create exactly {question_count} multiple-choice questions for this topic: {topic}
Difficulty: {difficulty}
Teacher instruction: {teacher_instruction}

Return only JSON in this format:
[
  {{
    "question_text": "...",
    "option_a": "...",
    "option_b": "...",
    "option_c": "...",
    "option_d": "...",
    "correct_option": "A"
  }}
]

Rules:
- correct_option must be one of A, B, C, D
- options must be concise and unique
- question_text should be clear for students
""".strip()

    request_payload = {
        "model": model_name,
        "messages": [
            {
                "role": "system",
                "content": "You generate strict JSON only. No markdown."
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        "temperature": 0.3,
        "max_tokens": 1800
    }

    req = urllib_request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(request_payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": os.getenv("APP_BASE_URL", "http://localhost:5000"),
            "X-Title": os.getenv("APP_TITLE", "Teacher Quiz Generator")
        },
        method="POST"
    )

    try:
        with urllib_request.urlopen(req, timeout=45) as response:
            body = response.read().decode("utf-8")
            response_data = json.loads(body)
    except urllib_error.HTTPError as http_err:
        body = http_err.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"OpenRouter API error: {body or http_err.reason}") from http_err
    except urllib_error.URLError as url_err:
        raise RuntimeError(f"Network error: {url_err.reason}") from url_err

    raw_text = _extract_openrouter_text(response_data).strip()
    if not raw_text:
        raise RuntimeError("AI response text is empty.")

    raw_text = _strip_markdown_json_fence(raw_text)

    try:
        questions = json.loads(raw_text)
    except json.JSONDecodeError as decode_error:
        raise RuntimeError("AI did not return valid JSON. Please regenerate.") from decode_error

    if not isinstance(questions, list) or not questions:
        raise RuntimeError("AI returned empty question list.")

    validated_questions = []
    for item in questions[:question_count]:
        if not isinstance(item, dict):
            continue
        correct_option = str(item.get("correct_option", "")).strip().upper()
        question_text = str(item.get("question_text", "")).strip()
        option_a = str(item.get("option_a", "")).strip()
        option_b = str(item.get("option_b", "")).strip()
        option_c = str(item.get("option_c", "")).strip()
        option_d = str(item.get("option_d", "")).strip()

        if (
            question_text
            and option_a
            and option_b
            and option_c
            and option_d
            and correct_option in {"A", "B", "C", "D"}
        ):
            validated_questions.append({
                "question_text": question_text,
                "option_a": option_a,
                "option_b": option_b,
                "option_c": option_c,
                "option_d": option_d,
                "correct_option": correct_option
            })

    if not validated_questions:
        raise RuntimeError("AI response format invalid. Please regenerate.")

    return validated_questions


@app.route('/')
def home():
    return render_template('index.html')


# ----------------- REGISTER -----------------
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        role_name = request.form['role']

        if role_name not in ALLOWED_REGISTRATION_ROLES:
            flash("Invalid role selected", "danger")
            return redirect(url_for('register'))

        # Check existing email
        if User.query.filter_by(email=email).first():
            flash("Email already registered", "danger")
            return redirect(url_for('register'))

        # Hash password
        hashed_password = generate_password_hash(password)

        # Create user
        new_user = User(username=username, email=email, password=hashed_password)
        db.session.add(new_user)
        db.session.commit()

        # Assign role
        role = Role.query.filter_by(role_name=role_name).first()
        if role:
            user_role = UserRole(user_id=new_user.id, role_id=role.id)
            db.session.add(user_role)
            db.session.commit()

        flash("Registration successful! Please login.", "success")
        return redirect(url_for('login'))

    return render_template('register.html')


# ----------------- LOGIN -----------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        user = User.query.filter_by(email=email).first()
        if not user:
            flash("User not found", "danger")
            return redirect(url_for('login'))

        # Check password
        if not check_password_hash(user.password, password):
            flash("Incorrect password", "danger")
            return redirect(url_for('login'))

        # Get role
        if user.roles:
            role_name = user.roles[0].role.role_name  # Use relationship correctly
        else:
            flash("User role not assigned", "danger")
            return redirect(url_for('login'))

        # Save session
        session['user_id'] = user.id
        session['username'] = user.username
        session['role'] = role_name

        # Redirect based on role
        if role_name == "Admin":
            return redirect(url_for('admin_dashboard'))
        elif role_name == "Student":
            return redirect(url_for('student_dashboard'))
        elif role_name == "Teacher":
            return redirect(url_for('teacher_dashboard'))
        else:
            flash("Role not recognized", "danger")
            return redirect(url_for('login'))

    return render_template('login.html')


# ----------------- DASHBOARDS -----------------
@app.route('/admin/dashboard')
@login_required
@role_required("Admin")
def admin_dashboard():
    return render_template('admin_dashboard.html', username=session.get('username'), role=session.get('role'))

@app.route('/student/dashboard')
@login_required
@role_required("Student")
def student_dashboard():
    return render_template('student_dashboard.html', username=session.get('username'), role=session.get('role'))

@app.route('/teacher/dashboard')
@login_required
@role_required("Teacher")
def teacher_dashboard():
    teacher_quizzes = (
        Quiz.query
        .filter_by(teacher_id=session.get('user_id'))
        .order_by(Quiz.created_at.desc())
        .all()
    )
    return render_template(
        'teacher_dashboard.html',
        username=session.get('username'),
        role=session.get('role'),
        quizzes=teacher_quizzes
    )


@app.route('/teacher/quiz/create', methods=['GET', 'POST'])
@login_required
@role_required("Teacher")
def create_quiz():
    if request.method == 'POST':
        title = request.form['title'].strip()
        description = request.form.get('description', '').strip()
        ai_generated_payload = request.form.get('ai_generated_payload', '').strip()

        if not title:
            flash("Quiz title is required", "danger")
            return redirect(url_for('create_quiz'))

        try:
            new_quiz = Quiz(
                title=title,
                description=description,
                teacher_id=session.get('user_id')
            )
            db.session.add(new_quiz)
            db.session.flush()

            if ai_generated_payload:
                ai_questions = json.loads(ai_generated_payload)
                for item in ai_questions:
                    db.session.add(Question(
                        quiz_id=new_quiz.id,
                        question_text=item["question_text"].strip(),
                        option_a=item["option_a"].strip(),
                        option_b=item["option_b"].strip(),
                        option_c=item["option_c"].strip(),
                        option_d=item["option_d"].strip(),
                        correct_option=item["correct_option"].strip().upper()
                    ))

            db.session.commit()
        except json.JSONDecodeError:
            db.session.rollback()
            flash("Invalid AI questions payload. Please regenerate.", "danger")
            return redirect(url_for('create_quiz'))
        except (KeyError, TypeError, ValueError):
            db.session.rollback()
            flash("AI questions format is invalid. Please regenerate.", "danger")
            return redirect(url_for('create_quiz'))

        flash("Quiz created successfully", "success")
        return redirect(url_for('teacher_dashboard'))

    return render_template('create_quiz.html')


@app.route('/teacher/quiz/generate-questions', methods=['POST'])
@login_required
@role_required("Teacher")
def generate_ai_questions():
    payload = request.get_json(silent=True) or {}
    topic = str(payload.get("topic", "")).strip()
    teacher_instruction = str(payload.get("teacher_instruction", "")).strip()
    difficulty = str(payload.get("difficulty", "medium")).strip().lower()
    try:
        question_count = int(payload.get("question_count", 5))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Question count must be a number."}), 400

    if not topic:
        return jsonify({"ok": False, "error": "Topic is required."}), 400

    if not teacher_instruction:
        return jsonify({"ok": False, "error": "Teacher instruction is required."}), 400

    if question_count < 1 or question_count > 20:
        return jsonify({"ok": False, "error": "Question count must be between 1 and 20."}), 400

    if difficulty not in {"easy", "medium", "hard"}:
        difficulty = "medium"

    try:
        questions = generate_questions_with_ai(
            topic=topic,
            teacher_instruction=teacher_instruction,
            question_count=question_count,
            difficulty=difficulty
        )
    except ValueError as value_error:
        return jsonify({"ok": False, "error": str(value_error)}), 400
    except RuntimeError as runtime_error:
        return jsonify({"ok": False, "error": str(runtime_error)}), 502

    return jsonify({"ok": True, "questions": questions})


@app.route('/student/quizzes')
@login_required
@role_required("Student")
def student_quizzes():
    quizzes = Quiz.query.order_by(Quiz.created_at.desc()).all()
    return render_template('student_quizzes.html', quizzes=quizzes)


# ----------------- LOGOUT -----------------
@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out successfully", "success")
    return redirect(url_for('login'))


if __name__ == '__main__':
    app.run(debug=True)
