# HR 简历筛选助手

这是一个 FDE 入门级 AI 应用项目。用户可以上传简历文件，输入岗位 JD，系统会调用 DeepSeek AI 分析候选人与岗位的匹配情况，并输出结构化筛选建议。

## 功能

- 支持上传 `.txt`、`.docx`、`.pdf` 简历
- 支持输入岗位 JD
- 自动分析候选人基本信息
- 自动提取技能关键词
- 自动总结工作经验
- 自动生成岗位匹配度
- 自动输出候选人优点和风险点
- 自动生成推荐面试问题
- 支持 DeepSeek AI 分析
- 支持本地规则兜底

## 技术栈

- Python
- FastAPI
- HTML / CSS / JavaScript
- DeepSeek API
- OpenAI SDK
- python-dotenv
- python-docx
- pypdf

## 运行方式

安装依赖：

```powershell
pip install fastapi uvicorn python-dotenv openai python-docx pypdf
创建 .env 文件：
DEEPSEEK_API_KEY=你的DeepSeekKey
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
启动服务：
python -m uvicorn app.main:app --reload --port 8000
浏览器打开：
http://127.0.0.1:8000
项目流程
上传简历 / 输入 JD
        ↓
后端解析简历文本
        ↓
调用 DeepSeek AI
        ↓
AI 返回结构化 JSON
        ↓
前端展示分析结果
如果没有配置 DeepSeek Key，或者 AI 调用失败，系统会自动使用本地规则版分析。
合规说明
本系统只能作为 HR 和面试官的辅助筛选工具。AI 不能直接决定候选人的录用或淘汰。
最终招聘决策必须由 HR 和面试官完成。