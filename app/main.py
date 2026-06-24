import base64
import json
import os
import re
from io import BytesIO

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI
from pydantic import BaseModel

load_dotenv()
app = FastAPI(title="HR Resume Screening Assistant")
app.mount("/static", StaticFiles(directory="static"), name="static")


class AnalyzeRequest(BaseModel):
    jd: str
    resume_text: str = ""
    filename: str = ""
    file_base64: str = ""


SKILL_WORDS = [
    "Python",
    "FastAPI",
    "PostgreSQL",
    "Docker",
    "AI API",
    "OpenAI",
    "MySQL",
    "Redis",
    "Linux",
]


@app.get("/")
def home():
    return FileResponse("static/index.html")


@app.post("/api/analyze")
def analyze(request: AnalyzeRequest):
    jd = request.jd

    if request.file_base64 and request.filename:
        file_bytes = base64.b64decode(request.file_base64)
        resume_text = extract_resume_text(request.filename, file_bytes)
    else:
        resume_text = request.resume_text
    if os.getenv("DEEPSEEK_API_KEY"):
         try:
           return analyze_with_deepseek(resume_text, jd)
         except Exception as error:
          print("DeepSeek 调用失败，自动使用规则版分析：", error)
    jd_skills = extract_skills(jd)
    resume_skills = extract_skills(resume_text)

    matched_skills = []
    missing_skills = []

    for skill in jd_skills:
        if skill in resume_skills:
            matched_skills.append(skill)
        else:
            missing_skills.append(skill)

    if len(jd_skills) == 0:
        match_score = 60
    else:
        match_score = int(len(matched_skills) / len(jd_skills) * 100)

    strengths = []
    for skill in matched_skills:
        strengths.append(f"简历中体现了 {skill} 相关经验")

    risks = []
    for skill in missing_skills:
        risks.append(f"{skill} 项目经验不明显，需要面试进一步确认")

    return {
        "candidate_basic_info": {
            "name": extract_name(resume_text),
            "email": extract_email(resume_text),
            "phone": extract_phone(resume_text)
        },
        "skill_keywords": resume_skills,
        "work_experience": extract_work_experience(resume_text),
        "match_score": match_score,
        "strengths": strengths,
        "risks": risks,
            "interview_questions": build_interview_questions(jd_skills, missing_skills),
    "decision_note": "AI 只能辅助筛选，不能直接决定录用或淘汰。最终招聘决策必须由 HR 和面试官完成。",
    "analysis_source": "rule_based"
}


def extract_skills(text: str):
    found_skills = []

    for skill in SKILL_WORDS:
        if skill.lower() in text.lower():
            found_skills.append(skill)

    return found_skills


def extract_name(text: str):
    patterns = [
        r"姓名[:：]\s*([^\n，, |]+)",
        r"Name[:：]\s*([A-Za-z\s]{2,40})",
    ]

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).strip()

    lines = text.splitlines()

    for line in lines[:8]:
        line = line.strip()

        if line == "":
            continue

        if "简历" in line or "个人" in line or "求职" in line:
            continue

        if "@" in line or re.search(r"1[3-9]\d{9}", line):
            continue

        if len(line) >= 2 and len(line) <= 8:
            return line

    return "暂未识别"


def extract_email(text: str):
    match = re.search(r"[\w\.-]+@[\w\.-]+\.\w+", text)
    if match:
        return match.group(0)
    return "暂未识别"


def extract_phone(text: str):
    match = re.search(r"1[3-9]\d{9}", text)
    if match:
        return match.group(0)
    return "暂未识别"


def extract_work_experience(text: str):
    lines = text.splitlines()

    experience_lines = []

    for line in lines:
        line = line.strip()

        if line == "":
            continue

        if (
            "经验" in line
            or "项目" in line
            or "负责" in line
            or "开发" in line
            or "公司" in line
        ):
            experience_lines.append(line)

    if len(experience_lines) == 0:
        return "简历中未提取到清晰的工作经验，需要 HR 进一步确认。"

    return "；".join(experience_lines[:5])


def build_interview_questions(jd_skills, missing_skills):
    questions = []

    if "FastAPI" in jd_skills:
        questions.append("你如何设计一个 FastAPI 项目的接口、路由和错误处理？")

    if "Docker" in jd_skills:
        questions.append("Docker 部署时你如何管理环境变量、镜像版本和日志？")

    if "PostgreSQL" in jd_skills:
        questions.append("PostgreSQL 查询变慢时，你会如何定位索引、SQL 和连接池问题？")

    if "AI API" in jd_skills or "OpenAI" in jd_skills:
        questions.append("你调用 AI API 时如何处理超时、重试和错误返回？")

    for skill in missing_skills:
        questions.append(f"JD 要求 {skill}，你是否有相关经验？如果没有，你会如何快速补齐？")

    questions.append("请介绍一个你最熟悉的后端项目：你负责哪些模块，遇到过什么问题？")
    questions.append("当线上接口出现 500 错误时，你会按什么顺序排查？")

    return questions[:8]


def extract_resume_text(filename: str, file_bytes: bytes):
    filename = filename.lower()

    if filename.endswith(".txt"):
        return extract_txt(file_bytes)

    if filename.endswith(".docx"):
        return extract_docx(file_bytes)

    if filename.endswith(".pdf"):
        return extract_pdf(file_bytes)

    return "暂时只支持 txt、docx、pdf 简历文件。"


def extract_txt(file_bytes: bytes):
    for encoding in ["utf-8-sig", "utf-8", "gbk"]:
        try:
            return file_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue

    return "文本编码无法识别，请换成 UTF-8 格式。"


def extract_docx(file_bytes: bytes):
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


def extract_pdf(file_bytes: bytes):
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(file_bytes))
    lines = []

    for page in reader.pages:
        text = page.extract_text()
        if text:
            lines.append(text)

    result = "\n".join(lines).strip()

    if result == "":
        return "PDF 没有提取到文字，可能是扫描版图片简历。"

    return result
def analyze_with_deepseek(resume_text: str, jd: str):
    client = OpenAI(
        api_key=os.getenv("DEEPSEEK_API_KEY"),
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
    )

    prompt = f"""
你是一个严谨的 HR 简历筛选助手。

请根据【岗位 JD】和【候选人简历】做辅助分析。

重要要求：
1. 只能输出 JSON，不要输出 Markdown。
2. AI 只能辅助筛选，不能直接决定录用或淘汰。
3. 不要基于年龄、性别、婚育、民族、籍贯、照片等敏感信息评价候选人。
4. 风险点必须围绕岗位能力、项目经验、技术证据不足来写。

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
{resume_text}
"""

    response = client.chat.completions.create(
        model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
        messages=[
            {"role": "system", "content": "你是一个专业、谨慎、合规的 HR AI 助手。"},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
    )

    content = response.choices[0].message.content
    result = json.loads(content)
    result["analysis_source"] = "deepseek"
    return result