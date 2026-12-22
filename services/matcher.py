import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Curated starter vocabulary. Extend this list for each role/industry.
SKILLS = [
    "python", "java", "c++", "c", "javascript", "typescript", "html", "css",
    "sql", "mysql", "postgresql", "mongodb", "pandas", "numpy", "scikit-learn",
    "machine learning", "deep learning", "natural language processing", "nlp",
    "computer vision", "tensorflow", "pytorch", "flask", "django", "fastapi",
    "react", "node.js", "git", "github", "docker", "aws", "azure", "linux",
    "data structures", "algorithms", "statistics", "excel", "power bi", "tableau",
    "rest api", "api", "communication", "project management"
]

def split_skills(value):
    return [x.strip().lower() for x in (value or "").split(",") if x.strip()]

def extract_skills(text):
    lower = (text or "").lower()
    found = []
    for skill in SKILLS:
        pattern = r"(?<![a-z0-9+#.])" + re.escape(skill) + r"(?![a-z0-9+#]|\.[a-z0-9])"
        if re.search(pattern, lower):
            found.append(skill)
    return sorted(set(found))

def analyze_match(resume_text, required_text, preferred_text=""):
    required = split_skills(required_text)
    preferred = split_skills(preferred_text)
    found = set(extract_skills(resume_text))
    matched = [s for s in required if s in found]
    missing = [s for s in required if s not in found]
    preferred_matches = [s for s in preferred if s in found]
    # Transparent baseline: required skills are equally weighted. Preferred skills
    # are reported separately and do not inflate the core required-skill score.
    score = (len(matched) / len(required) * 100) if required else 0
    return {
        "score": round(score, 1),
        "matched": matched,
        "missing": missing,
        "preferred": preferred_matches,
        "explanation": f"{len(matched)} of {len(required)} required skills found by keyword matching."
    }

def semantic_similarity(resume_text, job_description):
    """Optional textual similarity indicator, not a validated hiring score."""
    if not resume_text.strip() or not job_description.strip():
        return 0.0
    matrix = TfidfVectorizer(stop_words="english").fit_transform([resume_text, job_description])
    return round(float(cosine_similarity(matrix[0:1], matrix[1:2])[0][0] * 100), 1)
