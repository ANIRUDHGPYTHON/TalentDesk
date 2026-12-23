"""Multi-user server (works on Windows, Mac and Linux): python serve.py"""
import os
from waitress import serve
from app import app, db

with app.app_context():
    db.create_all()
print("TalentDesk running on port 5000")
serve(app, host=os.getenv("HOST", "127.0.0.1"), port=5000, threads=16)
