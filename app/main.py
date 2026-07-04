import base64
import json
import os
import re
import sqlite3
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI
from pydantic import BaseModel, Field

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
DB_PATH = DATA_DIR / "app.db"

APP_ACCESS_TOKEN = os.getenv("APP_ACCESS_TOKEN", "").strip()
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "8"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024

app = FastAPI(title="HR Resume Screening Assistant", version="1.1.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class AnalyzeRequest(BaseModel):
    jd: str = Field(..., min_length=10, max_length=12000)
    resume_text: str = Field(default="", max_length=30000)
    filename: str = Field(default="", max_length=255)
    file_base64: str = ""


class TemplateCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=80)
    category: str = Field(default="技术岗", max_length=40)
    jd: str = Field(..., min_length=10, max_length=12000)


SKILL_WORDS = [
    "Python",
    "FastAPI",
    "PostgreSQL",
    "Docker",
    "AI API",
    "OpenAI",
    "DeepSeek",
    "MySQL",
    "Redis",
    "Linux",
    "REST API",
    "Git",
    "CI/CD",
    "RAG",
    "LLM",
]


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/")
def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/analyze")
def analyze(request: Request, payload: AnalyzeRequest) -> dict[str, Any]:
    verify_access_token(request)

    jd = payload.jd.strip()
    resume_text = get_resume_text(payload)

    if len(resume_text.strip()) < 20:
        raise HTTPException(status_code=400, detail="简历内容太少，无法分析。")

    if os.getenv("DEEPSEEK_API_KEY"):
        try:
            result = analyze_with_deepseek(resume_text, jd)
        except Exception as error:
            print(f"DeepSeek 调用失败，自动使用规则版分析：{error}")
            result = rule_based_analysis(resume_text, jd)
    else:
        result = rule_based_analysis(resume_text, jd)

    record_id = save_analysis_record(jd=jd, resume_text=resume_text, result=result)
    result["record_id"] = record_id
    return result


@app.get("/api/templates")
def list_templates(request: Request) -> list[dict[str, Any]]:
    verify_access_token(request)
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT id, title, category, jd, created_at FROM job_templates ORDER BY id DESC"
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/templates")
def create_template(request: Request, payload: TemplateCreate) -> dict[str, Any]:
    verify_access_token(request)
    now = utc_now()
    with connect_db() as conn:
        cursor = conn.execute(
            """
            INSERT INTO job_templates (title, category, jd, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (payload.title.strip(), payload.category.strip() or "未分类", payload.jd.strip(), now),
        )
        conn.commit()
        template_id = cursor.lastrowid

    return {
        "id": template_id,
        "title": payload.title.strip(),
        "category": payload.category.strip() or "未分类",
        "jd": payload.jd.strip(),
        "created_at": now,
    }


@app.delete("/api/templates/{template_id}")
def delete_template(template_id: int, request: Request) -> dict[str, str]:
    verify_access_token(request)
    with connect_db() as conn:
        conn.execute("DELETE FROM job_templates WHERE id = ?", (template_id,))
        conn.commit()
    return {"status": "deleted"}


@app.get("/api/records")
def list_records(request: Request) -> list[dict[str, Any]]:
    verify_access_token(request)
    with connect_db() as conn:
        rows = conn.execute(
            """
            SELECT id, candidate_name, match_score, analysis_source, jd, resume_preview, result_json, created_at
            FROM analysis_records
            ORDER BY id DESC
            LIMIT 50
            """
        ).fetchall()

    records = []
    for row in rows:
        item = dict(row)
        item["result"] = json.loads(item.pop("result_json"))
        records.append(item)
    return records


@app.delete("/api/records")
def clear_records(request: Request) -> dict[str, str]:
    verify_access_token(request)
    with connect_db() as conn:
        conn.execute("DELETE FROM analysis_records")
        conn.commit()
    return {"status": "cleared"}


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with connect_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS job_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                jd TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analysis_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_name TEXT NOT NULL,
                match_score INTEGER NOT NULL,
                analysis_source TEXT NOT NULL,
                jd TEXT NOT NULL,
                resume_preview TEXT NOT NULL,
                result_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        count = conn.execute("SELECT COUNT(*) FROM job_templates").fetchone()[0]
        if count == 0:
            seed_templates(conn)
        conn.commit()


def seed_templates(conn: sqlite3.Connection) -> None:
    now = utc_now()
    templates = [
        (
            "Python 后端开发工程师",
            "技术岗",
            "Python 后端开发工程师\n要求：熟悉 FastAPI、PostgreSQL、Docker，有 AI API 调用经验，能排查线上接口问题。",
            now,
        ),
        (
            "AI 应用工程师",
            "AI 岗",
            "AI 应用工程师\n要求：熟悉 Python、LLM API、RAG、向量检索，能独立完成 AI 应用从开发到部署。",
            now,
        ),
        (
            "数据分析师",
            "数据岗",
            "数据分析师\n要求：熟悉 SQL、Python、数据可视化，能从业务问题出发完成指标分析和报告输出。",
            now,
        ),
    ]
    conn.executemany(
        "INSERT INTO job_templates (title, category, jd, created_at) VALUES (?, ?, ?, ?)",
        templates,
    )


def connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def save_analysis_record(jd: str, resume_text: str, result: dict[str, Any]) -> int:
    info = result.get("candidate_basic_info") or {}
    candidate_name = str(info.get("name") or "暂未识别")
    match_score = int(result.get("match_score") or 0)
    analysis_source = str(result.get("analysis_source") or "unknown")
    now = utc_now()

    with connect_db() as conn:
        cursor = conn.execute(
            """
            INSERT INTO analysis_records
            (candidate_name, match_score, analysis_source, jd, resume_preview, result_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                candidate_name,
                match_score,
                analysis_source,
                jd,
                resume_text[:1200],
                json.dumps(result, ensure_ascii=False),
                now,
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)


def utc_now() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def verify_access_token(request: Request) -> None:
    if not APP_ACCESS_TOKEN:
        return

    token = request.headers.get("X-App-Token", "").strip()
    if token != APP_ACCESS_TOKEN:
        raise HTTPException(status_code=401, detail="访问口令错误或缺失。")


def get_resume_text(payload: AnalyzeRequest) -> str:
    if not payload.file_base64 or not payload.filename:
        return payload.resume_text

    try:
        file_bytes = base64.b64decode(payload.file_base64)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="文件编码解析失败。") from exc

    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"文件过大，请上传 {MAX_UPLOAD_MB}MB 以内的简历。")

    return extract_resume_text(payload.filename, file_bytes)


def rule_based_analysis(resume_text: str, jd: str) -> dict[str, Any]:
    jd_skills = extract_skills(jd)
    resume_skills = extract_skills(resume_text)

    matched_skills = [skill for skill in jd_skills if skill in resume_skills]
    missing_skills = [skill for skill in jd_skills if skill not in resume_skills]

    match_score = 60 if not jd_skills else int(len(matched_skills) / len(jd_skills) * 100)

    strengths = [f"简历中体现了 {skill} 相关经验。" for skill in matched_skills]
    if not strengths:
        strengths.append("简历中存在一定相关经历，但与 JD 的直接匹配证据不足。")

    risks = [f"{skill} 项目经验不明显，需要面试进一步确认。" for skill in missing_skills]
    if not risks:
        risks.append("规则分析未发现明显缺口，仍建议由面试官复核项目深度。")

    return {
        "candidate_basic_info": {
            "name": extract_name(resume_text),
            "email": extract_email(resume_text),
            "phone": extract_phone(resume_text),
        },
        "skill_keywords": resume_skills,
        "work_experience": extract_work_experience(resume_text),
        "match_score": match_score,
        "strengths": strengths,
        "risks": risks,
        "interview_questions": build_interview_questions(jd_skills, missing_skills),
        "decision_note": "AI 只能辅助筛选，不能直接决定录用或淘汰。最终招聘决策必须由 HR 和面试官完成。",
        "analysis_source": "rule_based",
    }


def analyze_with_deepseek(resume_text: str, jd: str) -> dict[str, Any]:
    client = OpenAI(
        api_key=os.getenv("DEEPSEEK_API_KEY"),
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
    )

    prompt = f"""
你是一个严谨、合规的 HR 简历筛选助手。请根据岗位 JD 和候选人简历做辅助分析。

硬性要求：
1. 只能输出 JSON，不要输出 Markdown。
2. AI 只能辅助筛选，不能直接决定录用或淘汰。
3. 不要根据年龄、性别、婚育、民族、籍贯、照片等敏感信息评价候选人。
4. 风险点必须围绕岗位能力、项目经验、技术证据不足来写。
5. match_score 必须是 0 到 100 的整数，并给出保守评分。

JSON 格式必须是：
{{
  "candidate_basic_info": {{
    "name": "",
    "email": "",
    "phone": ""
  }},
  "skill_keywords": [],
  "work_experience": "",
  "match_score": 0,
  "strengths": [],
  "risks": [],
  "interview_questions": [],
  "decision_note": "AI 只能辅助筛选，不能直接决定录用或淘汰。最终招聘决策必须由 HR 和面试官完成。"
}}

【岗位 JD】
{jd}

【候选人简历】
{resume_text[:16000]}
"""

    response = client.chat.completions.create(
        model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
        messages=[
            {"role": "system", "content": "你是专业、谨慎、合规的 HR AI 助手。"},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
        timeout=45,
    )

    content = response.choices[0].message.content or "{}"
    result = json.loads(content)
    result["analysis_source"] = "deepseek"
    result.setdefault("decision_note", "AI 只能辅助筛选，不能直接决定录用或淘汰。最终招聘决策必须由 HR 和面试官完成。")
    return result


def extract_skills(text: str) -> list[str]:
    found_skills = []
    lower_text = text.lower()

    for skill in SKILL_WORDS:
        if skill.lower() in lower_text:
            found_skills.append(skill)

    return found_skills


def extract_name(text: str) -> str:
    patterns = [
        r"姓名[:：]\s*([^\n，, |]+)",
        r"Name[:：]\s*([A-Za-z\s]{2,40})",
    ]

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).strip()

    for line in text.splitlines()[:8]:
        line = line.strip()
        if not line:
            continue
        if any(word in line for word in ["简历", "个人", "求职", "电话", "邮箱"]):
            continue
        if "@" in line or re.search(r"1[3-9]\d{9}", line):
            continue
        if 2 <= len(line) <= 12:
            return line

    return "暂未识别"


def extract_email(text: str) -> str:
    match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
    return match.group(0) if match else "暂未识别"


def extract_phone(text: str) -> str:
    match = re.search(r"(?:(?:\+?86[- ]?)?1[3-9]\d{9})|(?:\+?\d[\d -]{7,}\d)", text)
    return match.group(0).strip() if match else "暂未识别"


def extract_work_experience(text: str) -> str:
    keywords = ["经验", "项目", "负责", "开发", "公司", "任职", "工作", "Project"]
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    experience_lines = [line for line in lines if any(keyword in line for keyword in keywords)]

    if not experience_lines:
        return "简历中未提取到清晰的工作经验，需要 HR 进一步确认。"

    return "；".join(experience_lines[:6])


def build_interview_questions(jd_skills: list[str], missing_skills: list[str]) -> list[str]:
    questions = []

    if "FastAPI" in jd_skills:
        questions.append("你如何设计一个 FastAPI 项目的接口、路由和错误处理？")
    if "Docker" in jd_skills:
        questions.append("Docker 部署时你如何管理环境变量、镜像版本和日志？")
    if "PostgreSQL" in jd_skills:
        questions.append("PostgreSQL 查询变慢时，你会如何定位索引、SQL 和连接池问题？")
    if "AI API" in jd_skills or "OpenAI" in jd_skills or "DeepSeek" in jd_skills:
        questions.append("你调用 AI API 时如何处理超时、重试、限流和错误返回？")

    for skill in missing_skills[:3]:
        questions.append(f"JD 要求 {skill}，你是否有相关经验？如果没有，你会如何快速补齐？")

    questions.append("请介绍一个你最熟悉的后端项目：你负责哪些模块，遇到过什么问题？")
    questions.append("当线上接口出现 500 错误时，你会按什么顺序排查？")

    return questions[:8]


def extract_resume_text(filename: str, file_bytes: bytes) -> str:
    lower_filename = filename.lower()

    if lower_filename.endswith(".txt"):
        return extract_txt(file_bytes)
    if lower_filename.endswith(".docx"):
        return extract_docx(file_bytes)
    if lower_filename.endswith(".pdf"):
        return extract_pdf(file_bytes)

    raise HTTPException(status_code=400, detail="暂时只支持 txt、docx、pdf 简历文件。")


def extract_txt(file_bytes: bytes) -> str:
    for encoding in ["utf-8-sig", "utf-8", "gbk"]:
        try:
            return file_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue

    raise HTTPException(status_code=400, detail="文本编码无法识别，请换成 UTF-8 格式。")


def extract_docx(file_bytes: bytes) -> str:
    from docx import Document

    document = Document(BytesIO(file_bytes))
    lines = []

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            lines.append(text)

    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                text = cell.text.strip()
                if text:
                    lines.append(text)

    return "\n".join(lines)


def extract_pdf(file_bytes: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(file_bytes))
    lines = []

    for page in reader.pages:
        text = page.extract_text()
        if text:
            lines.append(text)

    result = "\n".join(lines).strip()
    if not result:
        raise HTTPException(status_code=400, detail="PDF 没有提取到文字，可能是扫描版图片简历。")

    return result
