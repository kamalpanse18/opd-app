from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.engine.url import URL
from datetime import datetime, date
from dotenv import load_dotenv
import os

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "opd-secret-key")

# ─── DB Config ────────────────────────────────────────────────────────────────
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "opd_db")

# Using URL.create() safely handles special characters like @ in passwords
db_url = URL.create(
    drivername="mysql+pymysql",
    username=DB_USER,
    password=DB_PASSWORD,
    host=DB_HOST,
    port=DB_PORT,
    database=DB_NAME
)

app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)


# ─── MODELS ───────────────────────────────────────────────────────────────────

class Patient(db.Model):
    __tablename__ = "patients"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    gender = db.Column(db.String(10), nullable=False)
    age = db.Column(db.Integer, nullable=False)
    phone = db.Column(db.String(15), nullable=False)
    status = db.Column(db.String(10), default="Active", nullable=False)  # Active / Inactive
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    appointments = db.relationship("Appointment", backref="patient", lazy=True)
    consultations = db.relationship("Consultation", backref="patient", lazy=True)


class Appointment(db.Model):
    __tablename__ = "appointments"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False)
    doctor_name = db.Column(db.String(100), nullable=False)
    appointment_datetime = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(15), default="Scheduled", nullable=False)  # Scheduled / Completed / Cancelled

    consultation = db.relationship("Consultation", backref="appointment", uselist=False, lazy=True)


class Consultation(db.Model):
    __tablename__ = "consultations"

    id = db.Column(db.Integer, primary_key=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointments.id"), nullable=False, unique=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False)
    blood_pressure = db.Column(db.String(20))   # vitals_1
    temperature = db.Column(db.String(10))       # vitals_2
    notes = db.Column(db.Text)
    status = db.Column(db.String(10), default="Draft", nullable=False)  # Draft / Completed


# ─── PATIENT ROUTES ───────────────────────────────────────────────────────────

@app.route("/")
def index():
    return redirect(url_for("list_patients"))


@app.route("/patients")
def list_patients():
    search = request.args.get("search", "").strip()
    query = Patient.query
    if search:
        query = query.filter(
            (Patient.name.ilike(f"%{search}%")) | (Patient.phone.ilike(f"%{search}%"))
        )
    patients = query.order_by(Patient.created_at.desc()).all()
    return render_template("patients.html", patients=patients, search=search)


@app.route("/patients/create", methods=["GET", "POST"])
def create_patient():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        gender = request.form.get("gender", "").strip()
        age = request.form.get("age", "").strip()
        phone = request.form.get("phone", "").strip()
        status = request.form.get("status", "Active").strip()

        # Validations
        errors = []
        if not name:
            errors.append("Name is required.")
        if gender not in ("Male", "Female", "Other"):
            errors.append("Invalid gender.")
        if not age.isdigit() or int(age) <= 0:
            errors.append("Age must be a positive number.")
        if not phone or len(phone) < 7:
            errors.append("Valid phone number is required.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("patient_form.html")

        patient = Patient(name=name, gender=gender, age=int(age), phone=phone, status=status)
        db.session.add(patient)
        db.session.commit()
        flash("Patient created successfully!", "success")
        return redirect(url_for("list_patients"))

    return render_template("patient_form.html")


@app.route("/patients/<int:patient_id>/consultations")
def patient_consultations(patient_id):
    patient = Patient.query.get_or_404(patient_id)
    consultations = (
        Consultation.query
        .filter_by(patient_id=patient_id, status="Completed")
        .join(Appointment)
        .order_by(Appointment.appointment_datetime.desc())
        .all()
    )
    return render_template("patient_consultations.html", patient=patient, consultations=consultations)


# ─── APPOINTMENT ROUTES ───────────────────────────────────────────────────────

@app.route("/appointments/today")
def today_appointments():
    today = date.today()
    appointments = (
        Appointment.query
        .filter(
            db.func.date(Appointment.appointment_datetime) == today
        )
        .order_by(Appointment.appointment_datetime.asc())
        .all()
    )
    return render_template("appointments.html", appointments=appointments, today=today)


@app.route("/appointments/create", methods=["GET", "POST"])
def create_appointment():
    if request.method == "POST":
        patient_id = request.form.get("patient_id", "").strip()
        doctor_name = request.form.get("doctor_name", "").strip()
        appointment_datetime_str = request.form.get("appointment_datetime", "").strip()

        errors = []

        # Validate patient
        patient = Patient.query.get(patient_id)
        if not patient:
            errors.append("Patient not found.")
        elif patient.status != "Active":
            errors.append("Appointment can only be created for Active patients.")

        # Validate datetime
        appointment_dt = None
        if appointment_datetime_str:
            try:
                appointment_dt = datetime.strptime(appointment_datetime_str, "%Y-%m-%dT%H:%M")
                if appointment_dt <= datetime.now():
                    errors.append("Appointment must be scheduled in the future.")
            except ValueError:
                errors.append("Invalid date/time format.")
        else:
            errors.append("Appointment date and time are required.")

        if not doctor_name:
            errors.append("Doctor name is required.")

        if errors:
            for e in errors:
                flash(e, "danger")
            patients = Patient.query.filter_by(status="Active").all()
            return render_template("appointment_form.html", patients=patients)

        appointment = Appointment(
            patient_id=patient.id,
            doctor_name=doctor_name,
            appointment_datetime=appointment_dt,
            status="Scheduled"
        )
        db.session.add(appointment)
        db.session.commit()
        flash("Appointment booked successfully!", "success")
        return redirect(url_for("today_appointments"))

    patients = Patient.query.filter_by(status="Active").all()
    return render_template("appointment_form.html", patients=patients)


@app.route("/appointments/<int:appointment_id>/cancel", methods=["POST"])
def cancel_appointment(appointment_id):
    appointment = Appointment.query.get_or_404(appointment_id)
    if appointment.status != "Scheduled":
        flash("Only Scheduled appointments can be cancelled.", "danger")
        return redirect(url_for("today_appointments"))
    appointment.status = "Cancelled"
    db.session.commit()
    flash("Appointment cancelled.", "warning")
    return redirect(url_for("today_appointments"))


# ─── CONSULTATION ROUTES ──────────────────────────────────────────────────────

@app.route("/consultations/new/<int:appointment_id>", methods=["GET", "POST"])
def new_consultation(appointment_id):
    appointment = Appointment.query.get_or_404(appointment_id)

    # Business rules
    if appointment.status != "Scheduled":
        flash("Consultation can only be created for Scheduled appointments.", "danger")
        return redirect(url_for("today_appointments"))

    if appointment.consultation:
        flash("A consultation already exists for this appointment.", "warning")
        return redirect(url_for("view_consultation", consultation_id=appointment.consultation.id))

    if request.method == "POST":
        blood_pressure = request.form.get("blood_pressure", "").strip()
        temperature = request.form.get("temperature", "").strip()
        notes = request.form.get("notes", "").strip()

        if not blood_pressure or not temperature:
            flash("Both vitals (Blood Pressure and Temperature) are required.", "danger")
            return render_template("consultation_form.html", appointment=appointment)

        consultation = Consultation(
            appointment_id=appointment.id,
            patient_id=appointment.patient_id,
            blood_pressure=blood_pressure,
            temperature=temperature,
            notes=notes,
            status="Draft"
        )
        db.session.add(consultation)
        db.session.commit()
        flash("Consultation created as Draft.", "success")
        return redirect(url_for("view_consultation", consultation_id=consultation.id))

    return render_template("consultation_form.html", appointment=appointment)


@app.route("/consultations/<int:consultation_id>")
def view_consultation(consultation_id):
    consultation = Consultation.query.get_or_404(consultation_id)
    return render_template("consultation_view.html", consultation=consultation)


@app.route("/consultations/complete/<int:consultation_id>", methods=["POST"])
def complete_consultation(consultation_id):
    consultation = Consultation.query.get_or_404(consultation_id)

    if consultation.status == "Completed":
        flash("Consultation is already completed.", "info")
        return redirect(url_for("view_consultation", consultation_id=consultation_id))

    # Mark consultation as Completed
    consultation.status = "Completed"

    # Auto-update appointment status
    consultation.appointment.status = "Completed"

    db.session.commit()
    flash("Consultation marked as Completed. Appointment updated automatically.", "success")
    return redirect(url_for("view_consultation", consultation_id=consultation_id))


# ─── INIT DB ──────────────────────────────────────────────────────────────────

@app.cli.command("init-db")
def init_db():
    db.create_all()
    print("Database tables created.")


if __name__ == "__main__":
    app.run(debug=True)