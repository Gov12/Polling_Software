from datetime import datetime, timezone
from flask import Flask, render_template, redirect, url_for, request, flash, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, logout_user, login_required, current_user, UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import func, UniqueConstraint
import json
from flask import Response  # add at the top if not already imported  #new
import csv  #new
import io  #new

app = Flask(__name__)
app.config['SECRET_KEY'] = 'dev-secret-key'  # replace in production
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///polls.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"

@app.before_request  # new
def run_auto_expire():  # new
    if request.endpoint not in ("static",):  # skip static files
        auto_expire_polls()

@app.context_processor
def inject_now():
    return {'utcnow': lambda: datetime.now(timezone.utc)}

# -------------------- Models --------------------
class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    is_main_admin = db.Column(db.Boolean, default=False)  # new

    def set_password(self, pwd):
        self.password_hash = generate_password_hash(pwd)

    def check_password(self, pwd):
        return check_password_hash(self.password_hash, pwd)


class Poll(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    question = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    expiry_date = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'))

    options = db.relationship("Option", backref="poll", cascade="all, delete-orphan")
    votes = db.relationship("Vote", backref="poll", cascade="all, delete-orphan")


class Option(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.String(200), nullable=False)
    poll_id = db.Column(db.Integer, db.ForeignKey('poll.id'), nullable=False)
    votes = db.relationship("Vote", backref="option", cascade="all, delete-orphan")


class Vote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    poll_id = db.Column(db.Integer, db.ForeignKey('poll.id'), nullable=False)
    option_id = db.Column(db.Integer, db.ForeignKey('option.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint('user_id', 'poll_id', name='uq_user_poll_once'),
    )


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# -------------------- Helpers --------------------
def ensure_admin_seed():
    """Create an initial admin user if database is empty."""
    if User.query.count() == 0:
        admin = User(username="admin", is_admin=True, is_main_admin=True)  # new
        admin.set_password("admin123")
        db.session.add(admin)
        db.session.commit()


def admin_required():
    if not current_user.is_authenticated or not current_user.is_admin:
        abort(403)

def auto_expire_polls():
    now = datetime.utcnow()
    expired_polls = Poll.query.filter(
        Poll.expiry_date.isnot(None),
        Poll.is_active.is_(True),
        Poll.expiry_date < now
    ).all()
    for p in expired_polls:
        p.is_active = False
    if expired_polls:
        db.session.commit()

# -------------------- Routes: Auth --------------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not username or not password:
            flash("Username and password are required.", "warning")
            return render_template("register.html")
        if User.query.filter_by(username=username).first():
            flash("Username already exists.", "danger")
            return render_template("register.html")
        u = User(username=username)
        u.set_password(password)
        db.session.add(u)
        db.session.commit()
        flash("Registration successful. Please login.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            flash("Logged in successfully.", "success")
            return redirect(url_for("list_polls"))
        flash("Invalid credentials.", "danger")
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Logged out.", "info")
    return redirect(url_for("login"))


# -------------------- Routes: Polls --------------------
@app.route("/")
def index():
    return redirect(url_for("list_polls"))


@app.route("/polls")
def list_polls():
    polls = Poll.query.order_by(Poll.created_at.desc()).all()
    return render_template("polls.html", polls=polls)


@app.route("/polls/create", methods=["GET", "POST"])
@login_required
def create_poll():
    admin_required()
    if request.method == "POST":
        question = request.form.get("question", "").strip()
        options = [o.strip() for o in request.form.getlist("options[]") if o.strip()]
        expiry_date_str = request.form.get("expiry_date")  # new
        expiry_date = None  # new
        if expiry_date_str:  # new
            try:  # new
                expiry_date = datetime.fromisoformat(expiry_date_str)  # new
            except ValueError:  # new
                flash("Invalid date format. Use YYYY-MM-DDTHH:MM.", "warning")  # new
                return render_template("create_poll.html")  # new

        if not question or len(options) < 2:
            flash("Provide a question and at least two options.", "warning")
            return render_template("create_poll.html")

        poll = Poll(
            question=question,
            created_by=current_user.id,
            is_active=True,
            expiry_date=expiry_date  # new
        )
        db.session.add(poll)
        db.session.flush()
        for text in options:
            db.session.add(Option(text=text, poll_id=poll.id))
        db.session.commit()
        flash("Poll created.", "success")
        return redirect(url_for("list_polls"))
    return render_template("create_poll.html")


@app.route("/polls/<int:poll_id>", methods=["GET", "POST"])
@login_required
def poll_detail(poll_id):
    poll = Poll.query.get_or_404(poll_id)

    if current_user.is_admin:  # new
        flash("Admins cannot vote in polls.", "info")  # new
        return redirect(url_for("list_polls"))  # new

    existing_vote = Vote.query.filter_by(user_id=current_user.id, poll_id=poll.id).first()  # new

    if request.method == "POST":
        if not poll.is_active:
            flash("This poll is closed.", "warning")
            return redirect(url_for("list_polls"))  # new

        if existing_vote:  # new
            flash("You have already voted on this poll.", "info")  # new
            return redirect(url_for("list_polls"))  # new

        option_id = int(request.form.get("option_id", 0))
        option = Option.query.filter_by(id=option_id, poll_id=poll.id).first()
        if not option:
            flash("Invalid option.", "danger")
            return redirect(url_for("poll_detail", poll_id=poll.id))

        v = Vote(user_id=current_user.id, poll_id=poll.id, option_id=option.id)
        db.session.add(v)
        db.session.commit()
        flash("Vote recorded.", "success")
        return redirect(url_for("list_polls"))  # new

    return render_template("poll_detail.html", poll=poll, has_voted=bool(existing_vote))  # new


@app.route("/polls/<int:poll_id>/results")
@login_required
def results(poll_id):
    auto_expire_polls()  # new
    poll = Poll.query.get_or_404(poll_id)
    # new: only show results when poll closed/expired
    if poll.is_active and (not poll.expiry_date or datetime.utcnow() <= poll.expiry_date):
        flash("Results are not available until the poll closes.", "warning")
        return redirect(url_for("list_polls"))

    counts = (
        db.session.query(Option.id, Option.text, func.count(Vote.id))
        .outerjoin(Vote, Vote.option_id == Option.id)
        .filter(Option.poll_id == poll.id)
        .group_by(Option.id)
        .all()
    )
    labels = [c[1] for c in counts]
    values = [int(c[2]) for c in counts]
    total = sum(values)
    percentages = [round((v / total) * 100, 2) if total else 0 for v in values]

    return render_template(
        "results.html",
        poll=poll,
        labels=json.dumps(labels),
        values=json.dumps(values),
        percentages=percentages,
        total=total
    )

@app.route("/polls/<int:poll_id>/export")
@login_required
def export_poll(poll_id):
    admin_required()  # new
    poll = Poll.query.get_or_404(poll_id)

    # Collect vote counts
    counts = (
        db.session.query(Option.text, func.count(Vote.id))
        .outerjoin(Vote, Vote.option_id == Option.id)
        .filter(Option.poll_id == poll.id)
        .group_by(Option.id)
        .all()
    )

    # Create CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Option", "Votes"])
    for option_text, vote_count in counts:
        writer.writerow([option_text, vote_count])
    csv_data = output.getvalue()
    output.close()

    # Send as downloadable CSV
    filename = f"poll_{poll.id}_results.csv"
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment;filename={filename}"}
    )

@app.route("/admin/toggle/<int:poll_id>")
@login_required
def toggle_poll(poll_id):
    admin_required()
    poll = Poll.query.get_or_404(poll_id)
    if not poll.is_active:  # new
        flash("This poll is already closed and cannot be reopened.", "warning")  # new
        return redirect(url_for("list_polls"))  # new
    poll.is_active = False  # new (force one-way close)
    db.session.commit()
    flash("Poll closed and results will now be visible.", "info")  # new
    return redirect(url_for("list_polls"))



# -------------------- CLI / Init --------------------
@app.cli.command("init-db")
def init_db():
    """Initialize the database and seed an admin user if none exists."""
    db.create_all()
    ensure_admin_seed()
    print("Initialized the database. Admin login: admin / admin123")


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        ensure_admin_seed()
    app.run(debug=True)
