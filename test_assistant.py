import os, io
import tempfile
os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mkdtemp().replace("\\", "/") + "/test.db"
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
    assert "50.0% of required skills" in page and "Test Person" in page and "Basic mode" in page
    with m.app.app_context():
        for v in m.ResumeVersion.query.all():
            (m.UPLOAD_DIR / v.stored_name).unlink()

def test_new_features(monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from docx import Document
    from services import agent, resume_parser
    d = Document(); d.add_paragraph("SQL expert"); d.save(tmp_path / "r.docx")
    assert "SQL" in resume_parser.extract_text(tmp_path / "r.docx")
    doc = fitz.open(); doc.new_page().insert_text((50, 80), "PYTHON DEVELOPER", fontsize=32)
    doc[0].get_pixmap(dpi=150).save(tmp_path / "scan.png")
    assert "PYTHON" in resume_parser.extract_text(tmp_path / "scan.png")

    def login():
        web = m.app.test_client()
        web.post("/login", data={"email": "t@example.com", "password": "x"*12})
        return web
    with ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(lambda _: login().post("/assistant", data={"message": "hello"}).status_code, range(40)))
    assert codes == [302] * 40

    replies = iter([{"tool_calls": [{"function": {"name": "propose_status_change", "arguments": {"candidate_id": 1, "status": "shortlisted"}}}]},
                    {"content": "Please confirm."}])
    monkeypatch.setattr(agent, "chat", lambda _: next(replies))
    web = login()
    web.post("/assistant", data={"message": "shortlist Test Person"})
    assert "Confirm change" in web.get("/assistant").get_data(as_text=True)
    assert "Test Person" in web.get("/candidates.csv").get_data(as_text=True)
    other = m.app.test_client()
    other.post("/register", data=dict(name="N", email="n@example.com", password="y"*12, confirm="y"*12))
    assert other.get("/dashboard").status_code == 302
