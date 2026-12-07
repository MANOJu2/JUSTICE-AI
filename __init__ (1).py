"""
Application factory for JUSTICE AI.

Keeping app creation in a factory function (rather than a bare module-level
Flask() instance) means config can be swapped for tests, and routes/services
are only wired up once everything (upload dirs, env vars) is ready.
"""
import os
from flask import Flask
from dotenv import load_dotenv

load_dotenv()  # pulls GEMINI_API_KEY, OPENAI_API_KEY, etc. from .env


def create_app():
    app = Flask(__name__)

    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    app.config["UPLOAD_FOLDER"] = os.environ.get(
        "UPLOAD_FOLDER", os.path.join(os.getcwd(), "uploads")
    )
    app.config["REPORTS_FOLDER"] = os.environ.get(
        "REPORTS_FOLDER", os.path.join(os.getcwd(), "reports")
    )
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB upload cap

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["REPORTS_FOLDER"], exist_ok=True)

    from app.routes import bp as main_bp
    app.register_blueprint(main_bp)

    return app
