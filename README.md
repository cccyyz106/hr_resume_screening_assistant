# HR 简历筛选助手

面向企业内部试部署的 HR AI 辅助筛选工具。系统支持上传简历文件、输入岗位 JD，调用 DeepSeek 生成结构化分析结果，并在 AI 调用失败时自动使用本地规则兜底。

## 功能

- 支持 `.txt`、`.docx`、`.pdf` 简历解析
- 支持岗位 JD 输入和岗位模板管理
- 支持分析记录自动保存和回看
- 输出候选人基本信息、技能关键词、工作经验、匹配度、优势、风险点、推荐面试问题
- 支持 DeepSeek AI 分析
- 支持本地规则兜底
- 使用 SQLite 保存岗位模板和分析记录
- 支持企业访问口令 `APP_ACCESS_TOKEN`
- 支持上传文件大小限制 `MAX_UPLOAD_MB`
- 提供健康检查接口 `/health`
- 前端内置合规提醒

## 环境变量

复制 `.env.example` 为 `.env`，然后填写：

```env
DEEPSEEK_API_KEY=你的DeepSeekKey
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
APP_ACCESS_TOKEN=企业内部访问口令
MAX_UPLOAD_MB=8
DATA_DIR=./data
```

如果不配置 `APP_ACCESS_TOKEN`，系统不校验访问口令。企业部署建议配置。

## 本地运行

```powershell
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

访问：

```text
http://127.0.0.1:8000
```

## Docker 运行

构建镜像：

```powershell
docker build -t hr-resume-ai .
```

运行容器：

```powershell
docker run -d --name hr-resume-ai-app -p 8000:8000 --env-file .env -v hr_resume_data:/app/data hr-resume-ai
```

健康检查：

```text
http://127.0.0.1:8000/health
```

## 企业部署建议

正式进入企业环境前，建议继续补充：

- 公司统一登录或单点登录
- 分角色权限：HR、面试官、管理员
- 文件存储与定期清理策略
- 操作日志和日志脱敏
- OCR 支持扫描版 PDF
- Nginx/Caddy + HTTPS
- 接口限流和调用量统计

## 合规说明

本系统仅用于辅助 HR 和面试官整理候选人信息。AI 不能直接决定候选人的录用或淘汰，最终招聘决策必须由 HR 和面试官完成。
