"""Curated skill vocabulary used by the JD analyzer and scorer.

Lowercase canonical forms. Aliases collapse to the canonical name so that
"node.js", "nodejs", and "Node JS" all match the same skill.
"""

from __future__ import annotations

import re

PROGRAMMING_LANGUAGES = [
    "python", "java", "javascript", "typescript", "c", "c++", "c#", "go", "rust",
    "ruby", "php", "swift", "kotlin", "scala", "r", "matlab", "perl", "bash",
    "sql", "html", "css", "dart", "objective-c", "lua", "haskell", "elixir",
    "clojure", "f#", "groovy", "vb.net", "assembly",
]

WEB_FRAMEWORKS = [
    "react", "next.js", "vue", "angular", "svelte", "redux", "tailwind",
    "bootstrap", "jquery", "webpack", "vite", "node.js", "express", "nestjs",
    "django", "flask", "fastapi", "rails", "spring", "spring boot", "laravel",
    "asp.net", ".net core", "graphql", "rest api", "websocket",
]

DATA_AND_ML = [
    "pandas", "numpy", "scipy", "scikit-learn", "tensorflow", "pytorch", "keras",
    "xgboost", "lightgbm", "hugging face", "transformers", "spacy", "nltk",
    "opencv", "matplotlib", "seaborn", "plotly", "tableau", "power bi",
    "looker", "jupyter", "airflow", "dbt", "spark", "hadoop", "kafka", "flink",
    "snowflake", "databricks", "bigquery", "redshift", "elasticsearch",
    "machine learning", "deep learning", "nlp", "computer vision",
    "reinforcement learning", "data analysis", "data visualization",
    "feature engineering", "model deployment", "mlops", "a/b testing",
    "statistics", "regression", "classification", "clustering", "time series",
    "recommender systems", "neural networks", "llm", "rag", "fine-tuning",
    "prompt engineering",
]

DEVOPS_AND_CLOUD = [
    "aws", "azure", "gcp", "docker", "kubernetes", "terraform", "ansible",
    "jenkins", "github actions", "gitlab ci", "circleci", "argocd", "helm",
    "prometheus", "grafana", "datadog", "splunk", "linux", "unix", "nginx",
    "apache", "ci/cd", "microservices", "serverless", "lambda", "ec2", "s3",
    "rds", "dynamodb", "cloudformation", "cloudfront", "route 53", "iam",
    "eks", "ecs", "fargate", "vpc", "vault",
]

PLATFORMS = [
    "windows", "macos", "ios", "android", "linux desktop", "win32", "wpf",
    ".net", ".net core", "uwp", "electron",
]

DATABASES = [
    "mysql", "postgresql", "postgres", "mongodb", "redis", "sqlite", "oracle",
    "sql server", "mariadb", "cassandra", "couchdb", "neo4j", "firebase",
    "supabase", "cockroachdb",
]

TOOLS = [
    "git", "github", "gitlab", "bitbucket", "jira", "confluence", "slack",
    "trello", "asana", "notion", "figma", "postman", "swagger", "vs code",
    "intellij", "pycharm", "eclipse", "xcode", "android studio", "vim",
]

METHODOLOGIES = [
    "agile", "scrum", "kanban", "waterfall", "tdd", "bdd", "pair programming",
    "code review", "design patterns", "object oriented programming", "oop",
    "functional programming", "system design", "data structures", "algorithms",
    "distributed systems", "concurrency", "multithreading",
]

SOFT_SKILLS = [
    "leadership", "communication", "teamwork", "collaboration", "problem solving",
    "analytical thinking", "critical thinking", "time management",
    "project management", "mentoring", "stakeholder management",
    "presentation skills", "writing", "adaptability", "self-motivated",
    "attention to detail",
]

CANONICAL_SKILLS = sorted(set(
    PROGRAMMING_LANGUAGES + WEB_FRAMEWORKS + DATA_AND_ML + DEVOPS_AND_CLOUD
    + PLATFORMS + DATABASES + TOOLS + METHODOLOGIES + SOFT_SKILLS
))

ALIASES = {
    "nodejs": "node.js",
    "node js": "node.js",
    "reactjs": "react",
    "react.js": "react",
    "vuejs": "vue",
    "vue.js": "vue",
    "nextjs": "next.js",
    "next js": "next.js",
    "postgres": "postgresql",
    "ms sql": "sql server",
    "mssql": "sql server",
    "tf": "tensorflow",
    "k8s": "kubernetes",
    "gh actions": "github actions",
    "google cloud": "gcp",
    "google cloud platform": "gcp",
    "amazon web services": "aws",
    "ml": "machine learning",
    "dl": "deep learning",
    "natural language processing": "nlp",
    "cv": "computer vision",
    "object oriented": "oop",
    "object-oriented programming": "oop",
    "ds&a": "algorithms",
}


def canonicalize(term: str) -> str:
    t = term.lower().strip()
    return ALIASES.get(t, t)


_skill_patterns = None


def _build_patterns():
    global _skill_patterns
    if _skill_patterns is not None:
        return _skill_patterns
    patterns = []
    all_terms = set(CANONICAL_SKILLS) | set(ALIASES.keys())
    for term in sorted(all_terms, key=len, reverse=True):
        escaped = re.escape(term)
        pattern = re.compile(rf"(?<![A-Za-z0-9+#.]){escaped}(?![A-Za-z0-9+#])", re.IGNORECASE)
        patterns.append((pattern, canonicalize(term)))
    _skill_patterns = patterns
    return patterns


def find_skills(text: str) -> set[str]:
    """Return the set of canonical skill names appearing in `text`."""
    found: set[str] = set()
    for pattern, canonical in _build_patterns():
        if pattern.search(text):
            found.add(canonical)
    return found


_SOFT_SKILLS_SET = {canonicalize(s) for s in SOFT_SKILLS}


def find_hard_skills(text: str) -> set[str]:
    """Like find_skills, but excludes soft skills (leadership, communication, etc).

    Useful when deciding whether a section has 'real' technical content vs.
    just a perks/about-us paragraph that happens to mention soft skills.
    """
    return find_skills(text) - _SOFT_SKILLS_SET
