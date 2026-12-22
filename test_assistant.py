import os, io
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["OLLAMA_URL"] = "http://127.0.0.1:9"
import fitz, app as m

def test_upload_and_assistant():
    m.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with m.app.app_context():
        m.db.create_all()
    web = m.app.test_client()
    web.post("/register", data=dict(name="T", email="t@example.com", password="x"*12, confirm="x"*12))
    web.post("/jobs/new", data=dict(title="Python Developer", description="d", required_skills="python, sql"))
    web.post("/candidates/new", data=dict(full_name="Test Person"))
    doc = fitz.open(); doc.new_page().insert_text((50, 50), "Built tools in Python.")
    r = web.post("/candidates/1/upload", data={"consent": "yes", "resume": (io.BytesIO(doc.tobytes()), "a.pdf")})
    assert r.status_code == 302
    for q in ["hello", "Find the top 5 candidates for Python Developer", "compare the top two",
              "find candidates with python", "show recruitment progress", "who has not been interviewed", "what is a CV?"]:
        assert web.post("/assistant", data={"message": q}).status_code == 302
    page = web.get("/assistant").get_data(as_text=True)
    assert "50.0% of required skills" in page and "Test Person" in page and "isn&#39;t running" in page
    with m.app.app_context():
        for v in m.ResumeVersion.query.all():
            (m.UPLOAD_DIR / v.stored_name).unlink()
