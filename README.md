# 微信公众号评论区舆情分析工具

> 扫码登录公众号后台 → 全量抓取精选评论 → AI 逐条情感/主题标注 → 词云可视化 → 关键词检索

## 功能亮点

- **全量评论抓取**：自动翻页拉取文章全部精选评论（非仅前 20 条）
- **AI 逐条标注**：DeepSeek V4 Pro 为每条评论标注情感（正面/中性/负面）和主题（抽卡/氪金/bug/活动...）
- **多模型切换**：DashScope 通义千问（免费）↔ DeepSeek V4 Pro（付费），前端下拉一键切换
- **三级筛选**：情感 checkbox × 主题 checkbox × 关键词搜索，AND 交集精准定位
- **关键词高亮**：搜索结果在评论原文中黄色高亮
- **词库管理**：情感词/停用词/自定义词可配置，AI 辅助标注，前后端共享 `lexicon.json`
- **AI 分词优化**：大模型提取业务关键词，hover 下拉微调情感后一键入库
- **AI 深度分析**：自动归纳玩家情绪总结、主题聚类、改进建议
- **用户画像**：IP 属地分布、历史评论活跃度
- **可视化**：Chart.js 饼图/柱状图 + ECharts 词云 + 地域分布图

## 快速开始

### 1. 配置 API Key

编辑 `backend\.env`（从 `.env.example` 复制）：

```env
AI_PROVIDER=deepseek
DEEPSEEK_API_KEY=sk-xxxxxxxxxxxxxxxx  # DeepSeek 付费（推荐，准确率高）
DEEPSEEK_MODEL=deepseek-v4-pro

# 通义千问免费备用（可选）
# DASHSCOPE_API_KEY=sk-xxxxxxxxxxxxxxxx
```

### 2. 安装与启动

**Windows 运营人员**：双击 `一键启动.bat`（首次自动装环境）或 `启动.bat`（日常启动）

**开发者**：
```bash
cd backend
pip install -r requirements.txt
playwright install chromium
python app.py
# 浏览器打开 http://127.0.0.1:5000
```

### 3. 使用流程

1. 点击「登录公众号后台」，扫码登录
2. 选择文章或粘贴留言管理页 URL
3. 点击「开始分析」→ 自动抓取全量评论
4. 可选：点击「AI 逐条标注」用 DeepSeek 精准标注
5. 使用筛选栏按情感/主题/关键词过滤评论

## 技术栈

| 层 | 技术 |
|----|------|
| 前端 | 原生 HTML/CSS/JS (ES5)，Chart.js + ECharts |
| 后端 | Python 3 + Flask + httpx |
| 抓取 | Playwright 扫码登录 + 公众号后台接口逆向 |
| 分词 | jieba + 自定义词库 + 业务停用词 |
| AI | DashScope (Qwen) + DeepSeek V4 Pro (OpenAI SDK) |
| 词库 | JSON 文件前后端共享，线程安全增量更新 |

## 项目结构

```
├── 舆情分析工具.html           # 前端单页应用
├── 一键启动.bat / 启动.bat      # Windows 批处理脚本
└── backend/
    ├── app.py                   # Flask API 路由
    ├── ai_client.py             # 多 Provider AI 统一调用
    ├── analyzer.py              # jieba 分词 + 情感分类
    ├── config.py                # .env 配置加载
    ├── lexicon.py / lexicon.json # 词库管理
    ├── mp_crawler.py            # 评论翻页抓取
    ├── mp_login.py              # Playwright 扫码登录
    ├── requirements.txt         # pip 依赖
    ├── .env.example             # 配置模板
    └── *.txt                    # 停用词表
```

## API 端点

| 端点 | 说明 |
|------|------|
| `POST /api/login` | 扫码登录并持久化 Cookie/Token |
| `GET /api/login-status` | 检查登录态是否有效 |
| `GET /api/articles` | 获取最近已发表文章列表 |
| `POST /api/comments` | 抓取文章全部精选评论 + 词频统计 |
| `POST /api/ai-optimize-words` | AI 关键词提取 |
| `POST /api/ai-analyze` | AI 深度分析（情感、主题、建议） |
| `POST /api/ai-tag-comments` | AI 逐条评论标注（分批切片） |
| `GET/POST /api/lexicon` | 词库 CRUD |
| `POST /api/lexicon/suggest-sentiment` | AI 推荐词情感 |

## ⚠️ 免责声明

### 1. 项目目的与性质

本项目（以下简称"本项目"）是作为一个**技术研究与学习工具**而创建的，旨在探索和学习微信公众号后台数据采集技术与自然语言处理（NLP）技术。本项目仅供学习者和研究者作为技术交流之用。

### 2. 法律合规性声明

本项目开发者（以下简称"开发者"）郑重提醒用户在下载、安装和使用本项目时，严格遵守中华人民共和国相关法律法规，包括但不限于：
- 《中华人民共和国网络安全法》
- 《中华人民共和国数据安全法》
- 《中华人民共和国个人信息保护法》
- 微信公众平台相关协议与规范

用户应自行承担一切因使用本项目而可能引起的法律责任。

### 3. 使用目的限制

- 本项目严禁用于任何非法目的或非学习、非研究的商业行为。
- 本项目**仅限用于分析用户自己拥有管理权限的微信公众号**，禁止用于爬取、分析他人的公众号数据。
- 本项目不得用于任何形式的非法侵入他人计算机系统，不得用于任何侵犯他人知识产权或其他合法权益的行为。
- 严禁将本工具用于批量监控、竞品分析、水军操作等违反微信公众平台协议的行为。

### 4. API Key 使用声明

本项目支持接入第三方 AI 服务（DashScope 通义千问、DeepSeek）。用户使用这些服务时：
- 需自行注册并获取 API Key
- 需遵守相应服务商的使用条款和隐私政策
- 开发者不对 AI 服务的内容、准确性、可用性负责
- 开发者不为用户因使用 AI 服务产生的费用承担责任

### 5. 免责声明

开发者已尽最大努力确保本项目的正当性及安全性，但不对用户使用本项目可能引起的任何形式的直接或间接损失承担责任，包括但不限于：
- 因使用本项目导致的数据丢失、设备损坏
- 因使用本项目导致的账号被封禁、限制
- 因使用本项目引发的法律诉讼
- AI 分析结果的准确性和可靠性

### 6. 知识产权声明

本项目的代码知识产权归开发者所有，受著作权法和国际著作权条约保护。用户在遵守本声明及相关法律法规的前提下，可以下载和使用本项目。

项目中使用的第三方库（Flask、Playwright、jieba、Chart.js、ECharts 等）归各自版权所有者所有。

### 7. 最终解释权

关于本项目的最终解释权归开发者所有。开发者保留随时更改或更新本免责声明的权利。

---

## License

MIT
