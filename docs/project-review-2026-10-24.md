# AiReview 项目审查与 Qwen 3B 接入

日期：2026-10-24（Australia/Brisbane）

## 范围与结论

审查覆盖 Django/DRF 的账户与认证、语料上传和评审接口、评审模型与缓存、
LangChain 筛选客户端、Channels 聊天、Vue 模型配置与输出渲染、Docker/Vite
部署配置及依赖声明。采用静态代码检查、现有测试、前端构建和合成样本本地推理。
这不是逐行穷尽审计，也没有进行真实账户的完整浏览器流程或依赖漏洞扫描。

工作区原有大量未提交修改；本次只增量接入 3B、调整默认模型、增加回归测试并更新文档。

## 审查发现（尚未修复）

### P1：WebSocket 未校验登录身份与评审所有者

位置：`backend/src/chat/views.py:18-61`、`backend/src/ai_review/asgi.py`。
连接从 URL 获取 user_id 和 review_id，在读取评审前就 accept，后续数据库查询
使用 URL 中的 user_id，没有核对 `scope['user']`。AuthMiddlewareStack 本身不会
拒绝匿名连接。知道用户与评审 ID 的客户端可能以他人身份加载论文上下文、
调用模型并写入聊天历史。此结论来自静态控制流，未对真实账户尝试越权。

建议：从经过验证的连接身份获取用户，先核对评审归属再 accept；浏览器目前使用
DRF Token 登录，需要设计兼容的 WebSocket 认证方案，不能只加一个 session 判断。

### P1：模型输出被直接当作 HTML 渲染

位置：`frontend/src/views/review/components/Chat.vue:72`、
`frontend/src/views/postReview/PostReview.vue:195`。
回复只替换换行就交给 v-html，未进行 HTML 清理。恶意论文内容或模型输出若带有
带事件处理器的 HTML，可能触发脚本执行。`frontend/src/utils/auth.ts:19` 的登录
Token 存于 JavaScript 可读 cookie，因此存在账户凭证泄露风险。
未在用户浏览器执行攻击载荷。

建议：纯文本使用 Vue 插值配合 `white-space: pre-wrap`；确需富文本时使用受限
渲染器与可信的 HTML 清理库。

### P1：模型切换不能可靠区分缓存来源

位置：`backend/src/review/views.py:454` 的 LlmConfigView 和 `:1177-1203`。
保存配置直接替换 llm_parameters，没有生成版本时间；缓存版本只依赖 prompt
更新时间与 llm_parameters.updated_at，不包含 model_name、温度或 token 上限。
因此修改模型后可能继续返回旧模型的非空结果，影响 3B/7B 比较和结果溯源。

建议：使用规范化模型配置的摘要作为缓存版本，或服务端维护配置版本并记录生成模型。
修复前用新评审比较模型；本次没有批量清理缓存或改写人工决定。

### P2：配置保存失败仍可能提示成功

位置：`frontend/src/composables/llmConfig.ts:54-71`、
`frontend/src/views/review/components/ModelConfig.vue:155-175`。
updateConfig 捕获错误后只记录日志，没有再次抛出；调用方 await 后仍显示
Configuration Updated。getLLMConfig 也会吞掉重新读取失败的错误。

建议：将失败向调用方传播，成功保存并重新读取后才提示成功；失败时保留用户输入。

### P2：OTP 不存在或过期时返回服务器错误

位置：`backend/src/authentication/views.py:98`、`:170`。
ValidateOTPView 和 ResetPassword 在判断结果是否为空之前对 Redis get 结果
调用 decode。不存在的 OTP 返回 None，触发异常并最终返回 HTTP 500。

建议：先检查 None，再 decode 并比较；过期或无效 OTP 返回明确的 4xx。

推荐后续顺序：连接授权与输出转义 → 缓存来源 → 配置失败反馈与 OTP 错误处理。
以上问题属于原有流程，本次没有顺带修改。

## 已完成的 3B 接入

- 本机已有 `qwen2.5:3b-instruct`，约 1.9 GB，无需下载。
- 新评审的前端默认值和后端缺省模型改为 `qwen2.5:3b-instruct`。
- 创建评审和评审内的模型设置均提供 3B、7B、GPT-4o。
- 本地路由识别 3B、其短标签 `qwen2.5:3b`、7B 和环境变量指定的默认模型。
  标签原样传递；短标签需要 Ollama 安装相应标签。本机实际推理使用 instruct 标签。
- 筛选与聊天共享 `http://host.docker.internal:11434/v1`，使用占位 key `ollama`；
  GPT-4o 仍走原云端路径。本地模型的 API 费用估算为零，不代表硬件成本为零。
- 修复新增 3B 误走 OpenAI、错误计算云端费用的问题。
- 没有新增依赖或数据库迁移；保留现有评审保存的模型配置、非空缓存与人工决定。

## 验证结果与限制

- `docker compose exec -T -w /app/backend/src backend python manage.py test --verbosity 1`：
  11 项测试通过，Django 系统检查无问题。新增路由测试曾在修复前复现失败。
  项目其他 tests.py 暂无实际测试，11 项并不代表整个项目功能已被全面覆盖。
- `npm.cmd run build`：Vue/TypeScript 检查与生产构建通过；仍有 Browserslist 数据
  过期和部分资源块超过 500 kB 的构建警告，本次未升级依赖。
- 使用合成高血压运动试验，通过项目 ScreeningAPI 调用 3B 的 pre、PICO、
  Ask AI、detail_reason、post 均返回 HTTP 200 和非空内容，返回模型名为 3B。
- ChatConsumer.streaming_response 实际调用 3B，得到 15 个文本流块，正确包含
  合成研究的 5 mmHg 结果。保存方法替换为内存记录，没有写入现有聊天。
- 上述验证不等于实际 UI 登录、WebSocket 握手、数据库写入、批量评审和导出全流程
  验证，也不证明筛选准确率或临床结论。生产云端模型未发起付费请求。
- 已重启本地 backend 使新代码生效；entrypoint 会运行既有迁移流程。

## 使用与回退

刷新前端后创建新评审，默认即为 **Qwen 2.5 3B Instruct (Ollama)**。
现有评审需在模型设置中选择 3B 并 Apply Changes；比较模型请新建评审以避开旧缓存。
要切回 7B，选择 **Qwen 2.5 7B Instruct (Ollama)** 并应用即可。
要恢复新评审的全局默认值，需要同时修改前端 defaults/llm.ts 和后端
OLLAMA_MODEL（settings 默认值或环境覆盖），重新构建前端并重载后端。
不要用整体 git reset 回滚，这会覆盖工作区中先前尚未提交的修改。

参考：[Ollama 的 OpenAI 兼容接口](https://docs.ollama.com/api/openai-compatibility)、
[Qwen 2.5 3B 模型页](https://ollama.com/library/qwen2.5:3b)。
