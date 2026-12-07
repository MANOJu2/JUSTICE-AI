"""
JUSTICE AI - Flask entrypoint.

Run with:
    set FLASK_APP=run.py      (Windows)
    export FLASK_APP=run.py   (Linux/Mac)
    flask run

or simply:
    python run.py
"""
import os
from app import create_app

app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug)
