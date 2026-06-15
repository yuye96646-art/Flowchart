# cppideis Pro

企业级 AI 图表交付工作台：输入企业需求，生成专业 Mermaid 源码，实时预览，并导出到 Draw.io、ProcessOn 或企业内部绘图软件继续编辑。

## 能力

- 按企业需求生成专业图表源码。
- 支持 `flowchart`、`mindmap`、`sequenceDiagram`、`gantt`。
- 支持自动识别图表类型，也支持手动指定类型。
- 左侧源码编辑，右侧实时 Mermaid 预览。
- 支持预览缩放，便于审阅复杂图。
- 支持一键规范化 Mermaid 源码，自动补齐企业级思维导图维度并压短流程图节点文案。
- 支持交付质量检查，页面会提示 `交付合格` 或显示需要复核的问题。
- 下载 Mermaid 源码文件，下载前会自动规范化源码。
- 下载渲染后的 SVG。
- 复制规范化后的 Mermaid 源码，粘贴到 Draw.io / ProcessOn 的 Mermaid 导入入口继续编辑。
- 流程图使用 ELK + 正交折线布局，后端会自动规避回环、远距离回连和异常分支长绕线。

## 本地启动

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

打开：

```text
http://127.0.0.1:8000/
```

## 环境变量

创建 `.env`：

```text
DEEPSEEK_API_KEY=your-api-key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-pro
```

可以复制 `.env.example` 为 `.env` 后填写真实密钥。不要提交 `.env`，项目已在 `.gitignore` 中忽略它。

## API

健康检查：

```http
GET /health
```

生成图表：

```http
POST /generate
Content-Type: application/json

{
  "user_input": "描述企业需求",
  "diagram_type": "auto"
}
```

规范化已有 Mermaid 源码：

```http
POST /normalize
Content-Type: application/json

{
  "mermaid_code": "flowchart TD\nA[提交出口业务申请并同步填写全部贸易单证] --> B{资料完整?}"
}
```

检查图表交付质量：

```http
POST /quality
Content-Type: application/json

{
  "mermaid_code": "mindmap\n  出口业务\n    业务目标\n      提升效率"
}
```

`diagram_type` 可选：

- `auto`
- `flowchart`
- `mindmap`
- `sequencediagram`
- `gantt`

## 导入企业绘图软件

Draw.io：

1. 点击页面中的 `复制 Draw.io 源码`。
2. 打开 Draw.io。
3. 选择 `Arrange` / `Insert` / `Advanced` / `Mermaid`。
4. 粘贴源码并确认。

ProcessOn 或其他 Mermaid 兼容工具：

1. 复制页面左侧 Mermaid 源码。
2. 在目标工具中选择 Mermaid / 代码导入。
3. 粘贴后继续编辑。

## Render 部署

项目包含 `render.yaml`，可直接连接 Git 仓库部署。

需要在 Render 环境变量中配置：

- `DEEPSEEK_API_KEY`
- `DEEPSEEK_BASE_URL`
- `DEEPSEEK_MODEL`

健康检查路径：

```text
/health
```

## Docker 部署

构建：

```bash
docker build -t cppideis-pro .
```

运行：

```bash
docker run -p 8000:8000 \
  -e DEEPSEEK_API_KEY=your-api-key \
  -e DEEPSEEK_BASE_URL=https://api.deepseek.com \
  -e DEEPSEEK_MODEL=deepseek-v4-pro \
  cppideis-pro
```

## 通用公网启动命令

```bash
uvicorn app:app --host 0.0.0.0 --port $PORT
```

## 上线前自检

项目内置了不消耗 AI API 的自检脚本：

```bash
python scripts/verify_app.py
```

它会检查：

- 首页可访问。
- `/health` 正常。
- `/health` 会返回当前配置的 AI 模型名，便于公网排查环境变量。
- 图表类型参数校验正常。
- 流程图会强制使用 ELK 布局。
- 流程图长节点会被压缩成适合企业图交付的短标签。
- 流程图回连会被消除。
- 思维导图不会被误转成流程图，会补齐企业交付维度，并优先裁掉抽象口号类分支。
- `/quality` 会检查流程图和思维导图是否满足当前交付规则。

## 打包安全

- `.gitignore` 会忽略 `.env`、日志和缓存。
- `.dockerignore` 会避免把 `.env`、本地缓存、日志和 Codex 本地目录打进 Docker 镜像。
