"""
routes.py
----------
All HTTP routes for JUSTICE AI. State (current FIR text + analysis) is kept
in the Flask session as a case_id pointing to a small JSON blob on disk
under UPLOAD_FOLDER -- simple and dependency-free, appropriate for a
hackathon demo (swap for a real DB/session store for anything beyond that).
"""
import json
import logging
import os
import uuid
from datetime import datetime

from flask import (
    Blueprint, current_app, jsonify, render_template, request,
    send_file, session,
)
from werkzeug.utils import secure_filename

from app.services import ocr_service, fir_analyzer, pdf_service, email_service
from app.services.geocode_service import geocode_many
from app.services.ai_service import AIServiceError

logger = logging.getLogger(__name__)
bp = Blueprint("main", __name__)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "bmp", "tiff"}


def _allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def _case_store_path(case_id):
    return os.path.join(current_app.config["UPLOAD_FOLDER"], f"{case_id}.json")


def _save_case(case_id, data):
    with open(_case_store_path(case_id), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _load_case(case_id):
    path = _case_store_path(case_id)
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- pages ---

@bp.route("/")
def landing():
    return render_template("landing.html")


@bp.route("/dashboard")
def dashboard():
    case_id = session.get("case_id")
    case = _load_case(case_id) if case_id else None
    return render_template("dashboard.html", case=case)


# --------------------------------------------------------------- upload ---

@bp.route("/api/upload", methods=["POST"])
def upload_fir():
    if "fir_image" not in request.files:
        return jsonify({"error": "No file part 'fir_image' in request"}), 400

    file = request.files["fir_image"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400
    if not _allowed_file(file.filename):
        return jsonify({"error": f"Unsupported file type. Allowed: {sorted(ALLOWED_EXTENSIONS)}"}), 400

    case_id = str(uuid.uuid4())
    filename = secure_filename(f"{case_id}_{file.filename}")
    filepath = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
    file.save(filepath)

    try:
        raw_text = ocr_service.extract_text(filepath)
    except Exception as exc:
        logger.exception("OCR failed")
        return jsonify({"error": f"OCR failed: {exc}"}), 500

    try:
        cleaned_text = fir_analyzer.clean_ocr_text(raw_text) or raw_text
    except AIServiceError as exc:
        logger.warning("AI cleanup unavailable, using raw OCR text: %s", exc)
        cleaned_text = raw_text

    case = {
        "case_id": case_id,
        "image_filename": filename,
        "raw_text": raw_text,
        "fir_text": cleaned_text,
        "analysis": {"questions": [], "profiles": [], "roadmap": [], "locations": []},
        "geocoded_locations": [],
        "chat_history": [],
        "created_at": datetime.utcnow().isoformat(),
    }
    _save_case(case_id, case)
    session["case_id"] = case_id

    return jsonify(case)


# --------------------------------------------------------------- rescan ---

@bp.route("/api/rescan", methods=["POST"])
def rescan():
    """Re-run AI analysis (questions/profiles/roadmap/locations) on possibly-edited text."""
    body = request.get_json(force=True, silent=True) or {}
    case_id = body.get("case_id") or session.get("case_id")
    fir_text = body.get("fir_text")

    case = _load_case(case_id) if case_id else None
    if not case:
        return jsonify({"error": "No active case. Upload an FIR first."}), 404

    if fir_text is not None and fir_text.strip():
        case["fir_text"] = fir_text.strip()

    try:
        analysis = fir_analyzer.full_analysis(case["fir_text"])
    except AIServiceError as exc:
        return jsonify({"error": str(exc)}), 502

    case["analysis"] = analysis

    # Geocode extracted locations for the map (best-effort; failures are silent per-location).
    place_names = [loc["name"] for loc in analysis.get("locations", []) if loc.get("name")]
    case["geocoded_locations"] = geocode_many(place_names) if place_names else []

    _save_case(case_id, case)
    return jsonify(case)


# ----------------------------------------------------------------- chat ---

@bp.route("/api/chat", methods=["POST"])
def chat():
    body = request.get_json(force=True, silent=True) or {}
    case_id = body.get("case_id") or session.get("case_id")
    message = (body.get("message") or "").strip()

    if not message:
        return jsonify({"error": "Empty message"}), 400

    case = _load_case(case_id) if case_id else None
    if not case:
        return jsonify({"error": "No active case. Upload an FIR first."}), 404

    try:
        reply = fir_analyzer.chat_advisor(case["fir_text"], case["chat_history"], message)
    except AIServiceError as exc:
        return jsonify({"error": str(exc)}), 502

    case["chat_history"].append({"role": "user", "content": message})
    case["chat_history"].append({"role": "advisor", "content": reply})
    _save_case(case_id, case)

    return jsonify({"reply": reply, "chat_history": case["chat_history"]})


# ------------------------------------------------------------------ pdf ---

@bp.route("/api/report/pdf", methods=["GET"])
def download_pdf():
    case_id = request.args.get("case_id") or session.get("case_id")
    case = _load_case(case_id) if case_id else None
    if not case:
        return jsonify({"error": "No active case. Upload an FIR first."}), 404

    output_path = os.path.join(
        current_app.config["REPORTS_FOLDER"], f"JUSTICE_AI_Report_{case_id}.pdf"
    )
    pdf_service.build_report(output_path, case_id[:8], case["fir_text"], case["analysis"])

    return send_file(output_path, as_attachment=True, download_name="JUSTICE_AI_Report.pdf")


@bp.route("/api/report/email", methods=["POST"])
def email_pdf():
    body = request.get_json(force=True, silent=True) or {}
    case_id = body.get("case_id") or session.get("case_id")
    to_address = (body.get("to") or "").strip()

    if not to_address:
        return jsonify({"error": "Recipient email 'to' is required"}), 400

    case = _load_case(case_id) if case_id else None
    if not case:
        return jsonify({"error": "No active case. Upload an FIR first."}), 404

    output_path = os.path.join(
        current_app.config["REPORTS_FOLDER"], f"JUSTICE_AI_Report_{case_id}.pdf"
    )
    pdf_service.build_report(output_path, case_id[:8], case["fir_text"], case["analysis"])

    try:
        email_service.send_report_email(
            to_address=to_address,
            subject="JUSTICE AI - FIR Investigation Report",
            body="Please find attached the AI-assisted FIR investigation report.",
            attachment_path=output_path,
        )
    except email_service.EmailNotConfiguredError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        logger.exception("Email send failed")
        return jsonify({"error": f"Failed to send email: {exc}"}), 500

    return jsonify({"status": "sent", "to": to_address})


# ----------------------------------------------------------------- misc ---

@bp.route("/healthz")
def healthz():
    return jsonify({"status": "ok"})
