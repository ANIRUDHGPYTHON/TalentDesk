"""Recruitment assistant: rule-based intent router over real records.
A local Ollama model (optional) answers general questions only."""
import json, os, re, urllib.request
from .matcher import SKILLS, analyze_match, extract_skills

HELP = ("I can:\n- Find the top 5 candidates for a job\n- Compare the top two candidates for a job\n"
        "- Find candidates with Python and SQL\n- Show candidates not yet interviewed\n- Show recruitment progress")

def has(text, *words):
    return any(re.search(rf"\b{w}\b", text) for w in words)

def find_job(msg, jobs, last_id):
    named = [j for j in jobs if j.title.lower() in msg]
    if named:
        return max(named, key=lambda j: len(j.title))
    number = re.search(r"\bjob\s*#?(\d+)", msg)
    if number:
        return next((j for j in jobs if j.id == int(number[1])), None)
    if len(jobs) == 1:
        return jobs[0]
    return next((j for j in jobs if j.id == last_id), None)

def evidence(text, skills):
    for line in text.splitlines():
        if set(extract_skills(line)) & set(skills):
            return line.strip()[:140]
    return ""

def describe(rank, row):
    c, r, text = row
    out = (f"{rank}. {c.full_name} (#{c.id}, {c.status}): {r['score']}% of required skills\n"
           f"   Matched: {', '.join(r['matched']) or 'none'}\n"
           f"   Not found: {', '.join(r['missing']) or 'none'}\n"
           f"   Preferred found: {', '.join(r['preferred']) or 'none'}")
    quote = evidence(text, r["matched"])
    return out + (f"\n   Resume line: \"{quote}\"" if quote else "")

def ask_ollama(msg):
    body = json.dumps({"model": os.getenv("OLLAMA_MODEL", "llama3.2"), "stream": False,
                       "system": "You are the TalentDesk assistant. Answer briefly. Never invent candidate data.",
                       "prompt": msg}).encode()
    req = urllib.request.Request(os.getenv("OLLAMA_URL", "http://localhost:11434") + "/api/generate",
                                 body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return json.load(res)["response"].strip()
    except Exception:
        return "I can't answer general questions because the local AI model isn't running.\n\n" + HELP

def reply(message, jobs, people, interviewed_ids, last_job_id=None):
    """people: list of (candidate, resume_text). Returns (answer, job_id)."""
    msg = message.lower().strip()
    if re.fullmatch(r"(hi|hello|hey)[\s!.]*", msg):
        return "Hello! How can I help with recruitment today?", last_job_id
    if has(msg, "what can you do", "help"):
        return HELP, last_job_id
    if "interview" in msg and has(msg, "not", "haven't"):
        names = [f"- {c.full_name} (#{c.id}, {c.status})" for c, _ in people
                 if c.id not in interviewed_ids and c.status != "Interviewed"]
        return ("No interview on record:\n" + "\n".join(names)) if names else "Every candidate has an interview record.", last_job_id
    if has(msg, "progress", "pipeline"):
        counts = {}
        for c, _ in people:
            counts[c.status] = counts.get(c.status, 0) + 1
        return f"{len(people)} candidates\n" + "\n".join(f"- {k}: {v}" for k, v in counts.items()), last_job_id
    ranking = has(msg, "top", "best", "rank", "compare", "suitable")
    skills = [s for s in SKILLS if s in extract_skills(msg)]
    if skills and not ranking and has(msg, "find", "show", "who", "candidates"):
        hits = [f"- {c.full_name} (#{c.id}, {c.status})" for c, t in people if set(skills) <= set(extract_skills(t))]
        label = ", ".join(skills)
        return (f"Resumes mentioning {label}:\n" + "\n".join(hits)) if hits else f"No resume mentions all of: {label}.", last_job_id
    if ranking:
        job = find_job(msg, jobs, last_job_id)
        if not job:
            titles = ", ".join(j.title for j in jobs) or "none yet. Create a job first"
            return f"Which job do you mean? Active jobs: {titles}.", last_job_id
        rows = [(c, analyze_match(t, job.required_skills, job.preferred_skills), t)
                for c, t in people if t and c.status not in ("Rejected", "Withdrawn")]
        if not rows:
            return "No eligible candidates have an uploaded resume yet.", job.id
        rows.sort(key=lambda x: (-x[1]["score"], -len(x[1]["preferred"]), x[0].full_name))
        number = re.search(r"\btop\s+(\d+)", msg)
        limit = 2 if "compare" in msg else max(1, min(int(number[1]), 20)) if number else 5
        body = "\n\n".join(describe(i, row) for i, row in enumerate(rows[:limit], 1))
        return (f"{job.title}: ranked by required skills found, then preferred skills\n\n{body}\n\n"
                "This is keyword matching. Please read the resumes before deciding."), job.id
    return ask_ollama(message), last_job_id
