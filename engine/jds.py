"""
Hardcoded default JDs (Section 6 of the problem statement).
The engine does NOT depend on this file to function — score_engine.py
accepts any JD dict with the same shape, including ones parsed live
from free text (see jd_parser.py) for Bonus C.
"""

DEFAULT_JDS = [
    {
        "role": "Frontend Developer",
        "required_skills": ["HTML", "CSS", "JavaScript", "React.js", "Next.js", "Git", "REST API"],
        # note: "React.js or Next.js" in the source is an OR-group; handled specially below
        "or_groups": [["React.js", "Next.js"]],
        "preferred_skills": ["TypeScript", "Redux", "Zustand", "Responsive design", "Jest"],
        "cgpa_min": 6.5,
        "slots": 8,
    },
    {
        "role": "Backend Developer",
        "required_skills": ["Node.js", "Python", "Java", "REST API", "SQL", "NoSQL", "Git"],
        "or_groups": [["Node.js", "Python", "Java"], ["SQL", "NoSQL"]],
        "preferred_skills": ["Docker", "JWT", "OAuth", "API documentation", "Cloud"],
        "cgpa_min": 6.5,
        "slots": 10,
    },
    {
        "role": "Full Stack Developer",
        "required_skills": ["React.js", "Node.js", "Database", "REST API"],
        "or_groups": [],
        "preferred_skills": ["Firebase", "Cloud DB", "CI/CD", "GraphQL", "Git", "Deployment"],
        "cgpa_min": 7.0,
        "slots": 7,
    },
    {
        "role": "Database Developer",
        "required_skills": ["MySQL", "PostgreSQL", "Schema design", "Normalisation", "Query optimisation", "Indexing"],
        "or_groups": [["MySQL", "PostgreSQL"]],
        "preferred_skills": ["MongoDB", "Redis", "Stored procedures", "Aggregation pipelines", "ERD design"],
        "cgpa_min": 6.0,
        "slots": 3,
    },
    {
        "role": "API Integration Developer",
        "required_skills": ["REST API", "Postman", "Swagger", "JSON", "Backend language"],
        "or_groups": [],
        "preferred_skills": ["OAuth", "API key auth", "Webhook", "SDK integration", "API documentation"],
        "cgpa_min": 6.0,
        "slots": 2,
    },
]
