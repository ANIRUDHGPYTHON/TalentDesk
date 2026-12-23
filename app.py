import csv
import io
import os
from datetime import datetime, date, time
from functools import wraps
from pathlib import Path

from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory, abort, make_response
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask_wtf import FlaskForm
from flask_wtf.csrf import CSRFProtect
from wtforms import StringField, PasswordField, SubmitField, TextAreaField, SelectField, DateField, TimeField
from wtforms.validators import DataRequired, Email, Length, EqualTo, Optional
from dotenv import load_dotenv
from sqlalchemy import func, or_, event

from services.resume_parser import extract_text
from services.matcher import analyze_match, extract_skills
from services.agent import ask
from services.report_service import candidate_pdf

load_dotenv()
BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = Path("/tmp/private_uploads") if os.getenv("VERCEL") == "1" else BASE_DIR / "private_uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-this-secret"),
    SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'recruitment.db'}").replace("postgres://", "postgresql://", 1),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    MAX_CONTENT_LENGTH=8 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "0") == "1",
    WTF_CSRF_TIME_LIMIT=None,
)
db = SQLAlchemy(app)
csrf = CSRFProtect(app)

def _sqlite_setup(conn, _):
    if type(conn).__module__.startswith("sqlite3"):
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")

with app.app_context():
    event.listen(db.engine, "connect", _sqlite_setup)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message_category = "warning"

ALLOWED_EXTENSIONS = {"pdf", "docx", "png", "jpg", "jpeg"}
STATUSES = ["New", "Screening", "Shortlisted", "Interview Scheduled", "Interviewed", "Selected", "Rejected", "Withdrawn"]

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="recruiter")
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Job(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    department = db.Column(db.String(120), default="")
    location = db.Column(db.String(120), default="")
    description = db.Column(db.Text, nullable=False)
    required_skills = db.Column(db.Text, nullable=False)
    preferred_skills = db.Column(db.Text, default="")
    weights = db.Column(db.Text, default="")
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

class Candidate(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(160), nullable=False)
    email = db.Column(db.String(255), default="", index=True)
    phone = db.Column(db.String(60), default="")
    education = db.Column(db.String(255), default="")
    experience_years = db.Column(db.Float, default=0)
    location = db.Column(db.String(160), default="")
    source = db.Column(db.String(40), default="HR upload")
    consent = db.Column(db.Boolean, default=False, nullable=False)
    status = db.Column(db.String(40), default="New", nullable=False)
    rejection_reason = db.Column(db.String(255), default="")
    notes = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)

class ResumeVersion(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(db.Integer, db.ForeignKey("candidate.id"), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(255), nullable=False, unique=True)
    extracted_text = db.Column(db.Text, default="")
    skills = db.Column(db.Text, default="")
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)
    uploaded_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)

class MatchResult(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(db.Integer, db.ForeignKey("candidate.id"), nullable=False, index=True)
    job_id = db.Column(db.Integer, db.ForeignKey("job.id"), nullable=False, index=True)
    resume_version_id = db.Column(db.Integer, db.ForeignKey("resume_version.id"), nullable=False)
    score = db.Column(db.Float, nullable=False)
    matched_skills = db.Column(db.Text, default="")
    missing_skills = db.Column(db.Text, default="")
    preferred_matches = db.Column(db.Text, default="")
    explanation = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Interview(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(db.Integer, db.ForeignKey("candidate.id"), nullable=False)
    job_id = db.Column(db.Integer, db.ForeignKey("job.id"), nullable=False)
    scheduled_at = db.Column(db.DateTime, nullable=False)
    interviewer = db.Column(db.String(160), default="")
    mode = db.Column(db.String(30), default="Online")
    meeting_info = db.Column(db.String(500), default="")
    status = db.Column(db.String(40), default="Scheduled")
    feedback = db.Column(db.Text, default="")
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    action = db.Column(db.String(100), nullable=False)
    entity_type = db.Column(db.String(80), nullable=False)
    entity_id = db.Column(db.Integer, nullable=True)
    detail = db.Column(db.String(500), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    question = db.Column(db.String(500), nullable=False)
    answer = db.Column(db.Text, nullable=False)
    job_id = db.Column(db.Integer)

class RegisterForm(FlaskForm):
    name = StringField("Full name", validators=[DataRequired(), Length(max=120)])
    email = StringField("Work email", validators=[DataRequired(), Email(), Length(max=255)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=12, message="Use at least 12 characters.")])
    confirm = PasswordField("Confirm password", validators=[DataRequired(), EqualTo("password")])
    submit = SubmitField("Create account")

class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    submit = SubmitField("Sign in")

class JobForm(FlaskForm):
    title = StringField("Job title", validators=[DataRequired(), Length(max=160)])
    department = StringField("Department", validators=[Optional(), Length(max=120)])
    location = StringField("Location", validators=[Optional(), Length(max=120)])
    description = TextAreaField("Job description", validators=[DataRequired()])
    required_skills = StringField("Required skills (comma separated)", validators=[DataRequired()])
    preferred_skills = StringField("Preferred skills (comma separated)", validators=[Optional()])
    submit = SubmitField("Save job")

class CandidateForm(FlaskForm):
    full_name = StringField("Candidate name", validators=[DataRequired(), Length(max=160)])
    email = StringField("Email", validators=[Optional(), Email(), Length(max=255)])
    phone = StringField("Phone", validators=[Optional(), Length(max=60)])
    education = StringField("Education", validators=[Optional(), Length(max=255)])
    location = StringField("Location", validators=[Optional(), Length(max=160)])
    submit = SubmitField("Save candidate")

@login_manager.user_loader
def load_user(user_id):
    user = db.session.get(User, int(user_id))
    return user if user and user.active else None

def log_action(action, entity_type, entity_id=None, detail=""):
    db.session.add(AuditLog(actor_id=current_user.id if current_user.is_authenticated else None,
                            action=action, entity_type=entity_type, entity_id=entity_id, detail=detail[:500]))

def roles_required(*roles):
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapped
    return decorator

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def latest_resume(candidate_id):
    return ResumeVersion.query.filter_by(candidate_id=candidate_id).order_by(ResumeVersion.uploaded_at.desc()).first()

@app.context_processor
def inject_globals():
    return {"STATUSES": STATUSES}

@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    return render_template("landing.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    form = RegisterForm()
    if form.validate_on_submit():
        if User.query.filter(func.lower(User.email) == form.email.data.lower()).first():
            flash("An account with that email already exists.", "danger")
        else:
            user = User(name=form.name.data.strip(), email=form.email.data.lower(), role="recruiter")
            first = User.query.count() == 0
            user.role, user.active = ("admin" if first else "recruiter"), first
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.commit()
            if not first:
                log_action("registered", "user", user.id)
                db.session.commit()
                flash("Account created. An administrator must approve it before you can sign in.", "success")
                return redirect(url_for("login"))
            login_user(user)
            log_action("registered", "user", user.id)
            db.session.commit()
            flash("Account created. Ask an administrator to grant elevated access if needed.", "success")
            return redirect(url_for("dashboard"))
    return render_template("auth.html", form=form, mode="register")

@app.route("/login", methods=["GET", "POST"])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter(func.lower(User.email) == form.email.data.lower(), User.active.is_(True)).first()
        if user and user.check_password(form.password.data):
            login_user(user)
            session.clear()
            login_user(user)
            log_action("login", "user", user.id)
            db.session.commit()
            return redirect(url_for("dashboard"))
        flash("Invalid email or password.", "danger")
    return render_template("auth.html", form=form, mode="login")

@app.post("/logout")
@login_required
def logout():
    log_action("logout", "user", current_user.id)
    db.session.commit()
    logout_user()
    return redirect(url_for("index"))

@app.route("/assistant", methods=["GET", "POST"])
@login_required
def assistant():
    mine = ChatMessage.query.filter_by(user_id=current_user.id).order_by(ChatMessage.id.desc())
    if request.method == "POST":
        question = request.form.get("message", "").strip()[:500]
        if question:
            recent = mine.limit(4).all()[::-1]
            history = [(m.question, m.answer) for m in recent]
            last_job = recent[-1].job_id if recent else None
            texts = {r.candidate_id: r.extracted_text for r in ResumeVersion.query.order_by(ResumeVersion.uploaded_at).all()}
            people = [(c, texts.get(c.id, "")) for c in Candidate.query.all()]
            jobs = Job.query.filter_by(active=True).all()
            seen = {i.candidate_id for i in Interview.query.all()}
            uid = current_user.id
            db.session.close()  # free the database while the model thinks
            answer, job_id, action = ask(question, history, jobs, people, seen, STATUSES, last_job)
            session["action"] = action
            db.session.add(ChatMessage(user_id=uid, question=question, answer=answer, job_id=job_id))
            log_action("assistant_query", "user", uid)
            db.session.commit()
        return redirect(url_for("assistant", _anchor="latest"))
    return render_template("assistant.html", messages=mine.limit(20).all()[::-1])

@app.route("/dashboard")
@login_required
def dashboard():
    jobs = Job.query.filter_by(active=True).order_by(Job.created_at.desc()).all()
    total = Candidate.query.count()
    counts = {s: Candidate.query.filter_by(status=s).count() for s in STATUSES}
    avg = db.session.query(func.avg(MatchResult.score)).scalar() or 0
    recent = Candidate.query.order_by(Candidate.created_at.desc()).limit(8).all()
    return render_template("dashboard.html", jobs=jobs, total=total, counts=counts, avg=round(avg, 1), recent=recent)

@app.route("/jobs")
@login_required
def jobs():
    items = Job.query.order_by(Job.created_at.desc()).all()
    return render_template("jobs.html", jobs=items)

@app.route("/jobs/new", methods=["GET", "POST"])
@roles_required("admin", "hr_manager", "recruiter")
def job_new():
    form = JobForm()
    if form.validate_on_submit():
        job = Job(title=form.title.data.strip(), department=form.department.data or "", location=form.location.data or "",
                  description=form.description.data, required_skills=form.required_skills.data,
                  preferred_skills=form.preferred_skills.data or "", owner_id=current_user.id)
        db.session.add(job)
        db.session.flush()
        log_action("created", "job", job.id, job.title)
        db.session.commit()
        flash("Job created.", "success")
        return redirect(url_for("job_detail", job_id=job.id))
    return render_template("job_form.html", form=form, heading="Create job")

@app.route("/jobs/<int:job_id>")
@login_required
def job_detail(job_id):
    job = db.get_or_404(Job, job_id)
    results = MatchResult.query.filter_by(job_id=job.id).order_by(MatchResult.score.desc()).all()
    candidates = [(db.session.get(Candidate, r.candidate_id), r) for r in results]
    return render_template("job_detail.html", job=job, candidates=candidates)

@app.route("/candidates")
@login_required
def candidates():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    query = Candidate.query
    if q:
        query = query.filter(or_(Candidate.full_name.ilike(f"%{q}%"), Candidate.email.ilike(f"%{q}%"), Candidate.notes.ilike(f"%{q}%")))
    if status in STATUSES:
        query = query.filter_by(status=status)
    items = query.order_by(Candidate.created_at.desc()).all()
    return render_template("candidates.html", candidates=items, q=q, selected_status=status)

@app.route("/candidates.csv")
@login_required
def candidates_csv():
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["ID", "Name", "Email", "Phone", "Status", "Education", "Location"])
    safe = lambda v: "'" + v if v.startswith(("=", "+", "-", "@")) else v
    for c in Candidate.query.order_by(Candidate.id).all():
        writer.writerow([c.id] + [safe(v or "") for v in (c.full_name, c.email, c.phone, c.status, c.education, c.location)])
    log_action("exported", "candidates")
    db.session.commit()
    return make_response(out.getvalue(), 200, {"Content-Type": "text/csv; charset=utf-8", "Content-Disposition": "attachment; filename=candidates.csv"})

@app.route("/candidates/new", methods=["GET", "POST"])
@login_required
def candidate_new():
    form = CandidateForm()
    if form.validate_on_submit():
        normalized_email = (form.email.data or "").strip().lower()
        normalized_phone = (form.phone.data or "").strip()
        possible_duplicate = None
        if normalized_email:
            possible_duplicate = Candidate.query.filter(func.lower(Candidate.email) == normalized_email).first()
        if not possible_duplicate and normalized_phone:
            possible_duplicate = Candidate.query.filter_by(phone=normalized_phone).first()
        if possible_duplicate:
            flash("Possible duplicate candidate found. Review the existing profile before creating another record.", "warning")
            return redirect(url_for("candidate_detail", candidate_id=possible_duplicate.id))
        c = Candidate(full_name=form.full_name.data.strip(), email=normalized_email,
                      phone=normalized_phone, education=form.education.data or "",
                      location=form.location.data or "", created_by=current_user.id)
        db.session.add(c)
        db.session.flush()
        log_action("created", "candidate", c.id)
        db.session.commit()
        return redirect(url_for("candidate_detail", candidate_id=c.id))
    return render_template("candidate_form.html", form=form, heading="Add candidate")

@app.route("/candidates/<int:candidate_id>")
@login_required
def candidate_detail(candidate_id):
    c = db.get_or_404(Candidate, candidate_id)
    versions = ResumeVersion.query.filter_by(candidate_id=c.id).order_by(ResumeVersion.uploaded_at.desc()).all()
    matches = MatchResult.query.filter_by(candidate_id=c.id).order_by(MatchResult.created_at.desc()).all()
    interviews = Interview.query.filter_by(candidate_id=c.id).order_by(Interview.scheduled_at.desc()).all()
    return render_template("candidate_detail.html", candidate=c, versions=versions, matches=matches, interviews=interviews, jobs_for_match=Job.query.filter_by(active=True).all())

@app.post("/candidates/<int:candidate_id>/upload")
@login_required
def upload_resume(candidate_id):
    c = db.get_or_404(Candidate, candidate_id)
    file = request.files.get("resume")
    consent = request.form.get("consent") == "yes"
    if not consent:
        flash("Confirm that the candidate has consented to resume processing before uploading.", "warning")
        return redirect(url_for("candidate_detail", candidate_id=c.id))
    if not file or not file.filename or not allowed_file(file.filename):
        flash("Upload a PDF, DOCX, PNG or JPG resume.", "danger")
        return redirect(url_for("candidate_detail", candidate_id=c.id))
    safe_name = secure_filename(file.filename)
    stored = f"{c.id}_{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}{Path(file.filename).suffix.lower()}"
    path = UPLOAD_DIR / stored
    file.save(path)
    try:
        text = extract_text(path)
    except Exception:
        path.unlink(missing_ok=True)
        flash("Could not read this file. Scans and images need Tesseract OCR installed.", "danger")
        return redirect(url_for("candidate_detail", candidate_id=c.id))
    version = ResumeVersion(candidate_id=c.id, filename=safe_name, stored_name=stored,
                            extracted_text=text[:100000], skills=", ".join(extract_skills(text)),
                            uploaded_by=current_user.id)
    db.session.add(version)
    c.consent = True
    c.updated_at = datetime.utcnow()
    db.session.flush()
    log_action("uploaded_resume", "candidate", c.id, safe_name)
    db.session.commit()
    flash("Resume uploaded and parsed. Run matching against a job to calculate fit.", "success")
    return redirect(url_for("candidate_detail", candidate_id=c.id))

@app.post("/candidates/<int:candidate_id>/status")
@login_required
def update_status(candidate_id):
    c = db.get_or_404(Candidate, candidate_id)
    status = request.form.get("status")
    reason = request.form.get("rejection_reason", "").strip()
    if status not in STATUSES:
        abort(400)
    if status == "Rejected" and not reason:
        flash("Please record a job-related rejection reason.", "warning")
        return redirect(url_for("candidate_detail", candidate_id=c.id))
    session.pop("action", None)
    c.status = status
    c.rejection_reason = reason if status == "Rejected" else ""
    c.updated_at = datetime.utcnow()
    log_action("status_changed", "candidate", c.id, status)
    db.session.commit()
    flash("Candidate status updated.", "success")
    return redirect(url_for("candidate_detail", candidate_id=c.id))

@app.post("/match/<int:candidate_id>/<int:job_id>")
@login_required
def run_match(candidate_id, job_id):
    c, job = db.get_or_404(Candidate, candidate_id), db.get_or_404(Job, job_id)
    resume = latest_resume(c.id)
    if not resume:
        flash("Upload a resume before running a match.", "warning")
        return redirect(url_for("candidate_detail", candidate_id=c.id))
    result = analyze_match(resume.extracted_text, job.required_skills, job.preferred_skills)
    match = MatchResult(candidate_id=c.id, job_id=job.id, resume_version_id=resume.id,
                        score=result["score"], matched_skills=", ".join(result["matched"]),
                        missing_skills=", ".join(result["missing"]),
                        preferred_matches=", ".join(result["preferred"]),
                        explanation=result["explanation"])
    db.session.add(match)
    log_action("match_run", "candidate", c.id, f"job={job.id}; score={result['score']}")
    db.session.commit()
    flash(f"Match analysis complete: {result['score']:.1f}%. This is decision support, not an automated hiring decision.", "success")
    return redirect(url_for("candidate_detail", candidate_id=c.id))

@app.route("/compare")
@login_required
def compare():
    job_id = request.args.get("job_id", type=int)
    jobs = Job.query.filter_by(active=True).all()
    selected = db.session.get(Job, job_id) if job_id else (jobs[0] if jobs else None)
    rows = []
    if selected:
        latest = {}
        for m in MatchResult.query.filter_by(job_id=selected.id).order_by(MatchResult.created_at.desc()).all():
            if m.candidate_id not in latest:
                latest[m.candidate_id] = m
        for cid, m in latest.items():
            c = db.session.get(Candidate, cid)
            if c:
                rows.append((c, m))
        rows.sort(key=lambda x: x[1].score, reverse=True)
    return render_template("compare.html", jobs=jobs, selected=selected, rows=rows)

@app.route("/growth/<int:candidate_id>")
@login_required
def growth(candidate_id):
    c = db.get_or_404(Candidate, candidate_id)
    matches = MatchResult.query.filter_by(candidate_id=c.id).order_by(MatchResult.created_at.asc()).all()
    return render_template("growth.html", candidate=c, matches=matches)

@app.route("/interviews", methods=["GET", "POST"])
@login_required
def interviews():
    if request.method == "POST":
        candidate_id = request.form.get("candidate_id", type=int)
        job_id = request.form.get("job_id", type=int)
        day = request.form.get("day")
        hour = request.form.get("hour")
        if not candidate_id or not job_id or not day or not hour:
            flash("Complete candidate, job, date and time.", "warning")
        else:
            try:
                scheduled = datetime.combine(date.fromisoformat(day), time.fromisoformat(hour))
                interview = Interview(candidate_id=candidate_id, job_id=job_id, scheduled_at=scheduled,
                                      interviewer=request.form.get("interviewer", "")[:160],
                                      mode=request.form.get("mode", "Online"),
                                      meeting_info=request.form.get("meeting_info", "")[:500],
                                      created_by=current_user.id)
                db.session.add(interview)
                log_action("interview_scheduled", "candidate", candidate_id)
                db.session.commit()
                flash("Interview scheduled.", "success")
            except ValueError:
                flash("Invalid date or time.", "danger")
        return redirect(url_for("interviews"))
    items = Interview.query.order_by(Interview.scheduled_at.asc()).all()
    return render_template("interviews.html", interviews=items, candidates=Candidate.query.all(), jobs=Job.query.all())

@app.post("/interviews/<int:interview_id>/feedback")
@login_required
def interview_feedback(interview_id):
    item = db.get_or_404(Interview, interview_id)
    item.status = request.form.get("status", "Completed")[:40]
    item.feedback = request.form.get("feedback", "")[:5000]
    db.session.commit()
    flash("Interview feedback saved.", "success")
    return redirect(url_for("interviews"))

@app.route("/analytics")
@login_required
def analytics():
    status_counts = {s: Candidate.query.filter_by(status=s).count() for s in STATUSES}
    job_counts = [(j, MatchResult.query.filter_by(job_id=j.id).count()) for j in Job.query.order_by(Job.title).all()]
    total = Candidate.query.count()
    rejected = status_counts["Rejected"]
    withdrawn = status_counts["Withdrawn"]
    avg = db.session.query(func.avg(MatchResult.score)).scalar() or 0
    return render_template("analytics.html", status_counts=status_counts, job_counts=job_counts,
                           total=total, rejected=rejected, withdrawn=withdrawn, avg=round(avg, 1))

@app.route("/reports/candidate/<int:candidate_id>.pdf")
@login_required
def candidate_report(candidate_id):
    c = db.get_or_404(Candidate, candidate_id)
    latest = MatchResult.query.filter_by(candidate_id=c.id).order_by(MatchResult.created_at.desc()).first()
    pdf = candidate_pdf(c, latest)
    response = make_response(pdf)
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f'attachment; filename="candidate-{c.id}-report.pdf"'
    return response

@app.route("/files/<int:version_id>")
@login_required
def private_file(version_id):
    version = db.get_or_404(ResumeVersion, version_id)
    return send_from_directory(UPLOAD_DIR, version.stored_name, as_attachment=True, download_name=version.filename)

@app.route("/admin/users", methods=["GET", "POST"])
@roles_required("admin")
def admin_users():
    if request.method == "POST":
        user = db.get_or_404(User, request.form.get("user_id", type=int))
        role = request.form.get("role")
        if role not in ["admin", "hr_manager", "recruiter"]:
            abort(400)
        user.role = role
        user.active = request.form.get("active") == "yes"
        db.session.commit()
        flash("User access updated.", "success")
        return redirect(url_for("admin_users"))
    return render_template("admin_users.html", users=User.query.order_by(User.created_at.desc()).all())

@app.route("/audit")
@roles_required("admin", "hr_manager")
def audit():
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(250).all()
    return render_template("audit.html", logs=logs)

@app.errorhandler(403)
def forbidden(_):
    return render_template("error.html", code=403, message="You do not have permission to access this page."), 403

@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="The requested page was not found."), 404

@app.errorhandler(413)
def too_large(_):
    flash("File too large. Maximum upload size is 8 MB.", "danger")
    return redirect(request.referrer or url_for("dashboard"))

@app.cli.command("init-db")
def init_db():
    db.create_all()
    print("Database tables created.")

@app.cli.command("create-admin")
def create_admin():
    import getpass
    name = input("Admin name: ").strip()
    email = input("Admin email: ").strip().lower()
    password = getpass.getpass("Password (minimum 12 characters): ")
    if len(password) < 12:
        print("Password must be at least 12 characters.")
        return
    if User.query.filter_by(email=email).first():
        print("That email already exists.")
        return
    user = User(name=name, email=email, role="admin")
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    print("Admin account created.")

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=os.getenv("FLASK_DEBUG", "0") == "1")
