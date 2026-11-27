
import sqlite3
import os
import re
import uuid

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    send_from_directory,
    abort
)

from werkzeug.utils import secure_filename
from database import get_connection, init_db


# ==========================================
# FLASK APPLICATION CONFIGURATION
# ==========================================

app = Flask(__name__)
app.secret_key = "change-this-development-secret"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

UPLOAD_FOLDER = os.path.join(
    BASE_DIR,
    "uploads",
    "employee_documents"
)

ALLOWED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png"}
MAX_FILE_SIZE = 5 * 1024 * 1024

app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# ==========================================
# DOCUMENT FIELD CONFIGURATION
# ==========================================

DOCUMENT_FIELDS = {
    "resume": "Resume",
    "aadhaar": "Aadhaar Card",
    "pan": "PAN Card",
    "education": "Educational Certificate",
    "photo": "Photograph",
    "other_documents": "Other Document"
}


# ==========================================
# FILE VALIDATION
# ==========================================

def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_EXTENSIONS
    )


# ==========================================
# SAVE EMPLOYEE DOCUMENTS
# ==========================================

def save_documents(employee_id):
    saved_files = []

    for field, document_type in DOCUMENT_FIELDS.items():
        files = request.files.getlist(field)

        for file in files:
            if not file or not file.filename:
                continue

            if not allowed_file(file.filename):
                raise ValueError(
                    "Only PDF, JPG and PNG files are allowed."
                )

            file.seek(0, os.SEEK_END)
            size = file.tell()
            file.seek(0)

            if size > MAX_FILE_SIZE:
                raise ValueError(
                    "Each document must be smaller than 5 MB."
                )

            original_name = secure_filename(file.filename)
            extension = original_name.rsplit(".", 1)[1].lower()

            stored_name = f"{uuid.uuid4().hex}.{extension}"

            file.save(
                os.path.join(UPLOAD_FOLDER, stored_name)
            )

            saved_files.append({
                "employee_id": employee_id,
                "document_name": original_name,
                "document_type": document_type,
                "file_path": stored_name
            })

    return saved_files


# ==========================================
# INSERT DOCUMENT DETAILS INTO DATABASE
# ==========================================

def insert_documents(conn, documents):
    for doc in documents:
        conn.execute("""
            INSERT INTO employee_documents
            (employee_id, document_name, document_type, file_path)
            VALUES (?, ?, ?, ?)
        """, (
            doc["employee_id"],
            doc["document_name"],
            doc["document_type"],
            doc["file_path"]
        ))


# ==========================================
# EMPLOYEE FORM VALIDATION
# ==========================================

def validate_employee(form):

    required = [
        "employee_id",
        "full_name",
        "dob",
        "contact",
        "email",
        "address",
        "department",
        "designation",
        "joining_date",
        "employment_type",
        "emergency_contact"
    ]

    for field in required:
        if not form.get(field, "").strip():
            return f"{field.replace('_', ' ').title()} is required."

    if not re.fullmatch(
        r"[A-Za-z0-9_-]{2,30}",
        form["employee_id"]
    ):
        return (
            "Employee ID must contain 2-30 letters, "
            "numbers, hyphens or underscores."
        )

    if not re.fullmatch(r"[0-9]{10}", form["contact"]):
        return "Contact number must contain exactly 10 digits."

    if not re.fullmatch(
        r"[0-9]{10}",
        form["emergency_contact"]
    ):
        return "Emergency contact must contain exactly 10 digits."

    if not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        form["email"]
    ):
        return "Please enter a valid email address."

    return None


# ==========================================
# DASHBOARD
# ==========================================

@app.route("/")
def home():

    conn = get_connection()

    total = conn.execute(
        "SELECT COUNT(*) FROM employees"
    ).fetchone()[0]

    departments = conn.execute(
        "SELECT COUNT(DISTINCT department) FROM employees"
    ).fetchone()[0]

    full_time = conn.execute("""
        SELECT COUNT(*) FROM employees
        WHERE LOWER(employment_type) LIKE '%full%'
    """).fetchone()[0]

    interns = conn.execute("""
        SELECT COUNT(*) FROM employees
        WHERE LOWER(employment_type) LIKE '%intern%'
    """).fetchone()[0]

    department_data = conn.execute("""
        SELECT department, COUNT(*) AS employee_count
        FROM employees
        GROUP BY department
        ORDER BY employee_count DESC
    """).fetchall()

    recent = conn.execute("""
        SELECT * FROM employees
        ORDER BY id DESC
        LIMIT 5
    """).fetchall()

    conn.close()

    # Calculate department chart bar widths

    max_count = max(
        [row["employee_count"] for row in department_data],
        default=1
    )

    chart_data = []

    for row in department_data:
        chart_data.append({
            "department": row["department"],
            "employee_count": row["employee_count"],
            "percentage": round(
                row["employee_count"] / max_count * 100
            )
        })

    return render_template(
        "index.html",
        total=total,
        departments=departments,
        full_time=full_time,
        interns=interns,
        recent=recent,
        chart_data=chart_data
    )


# ==========================================
# ADD / REGISTER EMPLOYEE
# ==========================================

@app.route("/add_employee", methods=["GET", "POST"])
def add_employee():

    if request.method == "POST":

        error = validate_employee(request.form)

        if error:
            flash(error, "error")
            return redirect(url_for("add_employee"))

        conn = get_connection()
        saved_files = []

        try:

            saved_files = save_documents(
                request.form["employee_id"]
            )

            conn.execute("""
                INSERT INTO employees (
                    employee_id,
                    full_name,
                    dob,
                    contact,
                    email,
                    address,
                    department,
                    designation,
                    joining_date,
                    employment_type,
                    emergency_contact
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                request.form["employee_id"],
                request.form["full_name"],
                request.form["dob"],
                request.form["contact"],
                request.form["email"],
                request.form["address"],
                request.form["department"],
                request.form["designation"],
                request.form["joining_date"],
                request.form["employment_type"],
                request.form["emergency_contact"]
            ))

            insert_documents(conn, saved_files)

            conn.commit()

            flash(
                "Employee registered successfully!",
                "success"
            )

            return redirect(url_for("employee_list"))

        except sqlite3.IntegrityError:

            conn.rollback()
            flash("Employee ID already exists.", "error")

        except ValueError as error:

            conn.rollback()
            flash(str(error), "error")

        except Exception:

            conn.rollback()

            flash(
                "Something went wrong while saving the employee.",
                "error"
            )

        finally:
            conn.close()

        # Remove newly uploaded files if registration failed

        for doc in saved_files:

            path = os.path.join(
                UPLOAD_FOLDER,
                doc["file_path"]
            )

            if os.path.exists(path):
                os.remove(path)

        return redirect(url_for("add_employee"))

    return render_template("add_employee.html")


# ==========================================
# EMPLOYEE LIST AND SEARCH
# ==========================================

@app.route("/employees")
def employee_list():

    search = request.args.get("search", "").strip()

    conn = get_connection()

    employees = conn.execute("""
        SELECT * FROM employees
        WHERE employee_id LIKE ? OR full_name LIKE ?
        ORDER BY id DESC
    """, (
        f"%{search}%",
        f"%{search}%"
    )).fetchall()

    conn.close()

    return render_template(
        "employee_list.html",
        employees=employees,
        search=search
    )


# ==========================================
# EMPLOYEE DETAILS
# ==========================================

@app.route("/employee/<employee_id>")
def employee_details(employee_id):

    conn = get_connection()

    employee = conn.execute("""
        SELECT * FROM employees
        WHERE employee_id = ?
    """, (employee_id,)).fetchone()

    if not employee:
        conn.close()
        abort(404)

    documents = conn.execute("""
        SELECT * FROM employee_documents
        WHERE employee_id = ?
    """, (employee_id,)).fetchall()

    conn.close()

    return render_template(
        "employee_details.html",
        employee=employee,
        documents=documents
    )


# ==========================================
# EDIT EMPLOYEE
# ==========================================

@app.route("/edit_employee/<employee_id>", methods=["GET", "POST"])
def edit_employee(employee_id):

    conn = get_connection()

    employee = conn.execute("""
        SELECT * FROM employees
        WHERE employee_id = ?
    """, (employee_id,)).fetchone()

    if not employee:
        conn.close()
        abort(404)

    if request.method == "POST":

        error = validate_employee(request.form)

        if error:
            conn.close()

            flash(error, "error")

            return redirect(url_for(
                "edit_employee",
                employee_id=employee_id
            ))

        try:

            conn.execute("""
                UPDATE employees SET
                    full_name = ?,
                    dob = ?,
                    contact = ?,
                    email = ?,
                    address = ?,
                    department = ?,
                    designation = ?,
                    joining_date = ?,
                    employment_type = ?,
                    emergency_contact = ?
                WHERE employee_id = ?
            """, (
                request.form["full_name"],
                request.form["dob"],
                request.form["contact"],
                request.form["email"],
                request.form["address"],
                request.form["department"],
                request.form["designation"],
                request.form["joining_date"],
                request.form["employment_type"],
                request.form["emergency_contact"],
                employee_id
            ))

            conn.commit()

            flash(
                "Employee updated successfully!",
                "success"
            )

            return redirect(url_for(
                "employee_details",
                employee_id=employee_id
            ))

        except Exception:

            conn.rollback()
            flash("Unable to update employee.", "error")

    conn.close()

    return render_template(
        "edit_employee.html",
        employee=employee
    )


# ==========================================
# DELETE EMPLOYEE
# ==========================================

@app.route("/delete_employee/<employee_id>", methods=["POST"])
def delete_employee(employee_id):

    conn = get_connection()

    documents = conn.execute("""
        SELECT file_path FROM employee_documents
        WHERE employee_id = ?
    """, (employee_id,)).fetchall()

    employee = conn.execute("""
        SELECT employee_id FROM employees
        WHERE employee_id = ?
    """, (employee_id,)).fetchone()

    if not employee:
        conn.close()
        abort(404)

    conn.execute("""
        DELETE FROM employee_documents
        WHERE employee_id = ?
    """, (employee_id,))

    conn.execute("""
        DELETE FROM employees
        WHERE employee_id = ?
    """, (employee_id,))

    conn.commit()
    conn.close()

    # Delete the employee's uploaded files

    for doc in documents:

        path = os.path.join(
            UPLOAD_FOLDER,
            doc["file_path"]
        )

        if os.path.isfile(path):
            os.remove(path)

    flash(
        "Employee deleted successfully!",
        "success"
    )

    return redirect(url_for("employee_list"))


# ==========================================
# DOWNLOAD EMPLOYEE DOCUMENT
# ==========================================

@app.route("/document/<int:document_id>")
def view_document(document_id):

    conn = get_connection()

    document = conn.execute("""
        SELECT * FROM employee_documents
        WHERE id = ?
    """, (document_id,)).fetchone()

    conn.close()

    if not document:
        abort(404)

    return send_from_directory(
        UPLOAD_FOLDER,
        document["file_path"],
        as_attachment=True,
        download_name=document["document_name"]
    )


# ==========================================
# FILE SIZE ERROR HANDLER
# ==========================================

@app.errorhandler(413)
def file_too_large(error):

    flash(
        "Upload limit exceeded. Maximum request size is 30 MB.",
        "error"
    )

    return redirect(url_for("add_employee"))


# ==========================================
# RUN FLASK APPLICATION
# ==========================================

if __name__ == "__main__":

    init_db()

    app.run(debug=True)
