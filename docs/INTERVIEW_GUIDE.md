# AgentCenterService 面试通关宝典（AI 应用开发岗）

> 适用岗位：**AI 应用开发工程师 / 大模型后端工程师 / Agent 工程化开发**  
> 对应项目：**企业级多租户 AI 智能体中台与混合 RAG 助教系统（AgentCenterService）**

---

## 一、 简历模板（可直接复用）

### 项目名称
**企业级多租户 AI 智能体中台与混合 RAG 助教系统（AgentCenterService）**

### 核心技术栈
* **AI 与检索层**：Python 3.12、FastAPI、LangGraph、LangChain、MCP（Streamable HTTP）、Google A2A 协议、Milvus（稠密 + 稀疏混合检索）、BGE-M3、BGE-Reranker、BERT、Rank-BM25
* **微服务与网关底座**：Java 17、Spring Cloud Gateway（WebFlux）、Spring Boot 3、Resilience4j、OpenFeign、Nacos
* **存储与基础设施**：MySQL（SQLAlchemy 2.0 Async）、PostgreSQL（LangGraph Checkpointer）、Redis（Pub/Sub & 限流缓存）、Docker Compose

### 项目背景
面向在线教育平台（天机学堂）打造的跨语言多租户 AI 智能体中台。打通“C 端业务网关 → Java BFF 防腐层（`tj-aigc`）→ 多租户开放网关（`agent-center-gateway`）→ Python 智能体编排中台（`agent-center`）→ MCP 工具服务 / 混合 RAG 引擎 → 后端业务网关与课程/交易微服务”全链路双向闭环，落地智能选课推荐、课程咨询、优惠券试算预下单与论坛异步答疑等核心业务。

### 核心工作与工程亮点（STAR 写法）
1. **双模多协议智能体编排架构**：设计「进程内 LangGraph 子图路由（`1001`）」与「基于 Google A2A 协议的跨服务多智能体协同（`1003`）」双模可切换编排体系；将 A2A 5 类垂类智能体（推荐/购买/咨询/知识/兜底）收敛为单 ASGI 进程多路由挂载，消除多进程 `fork` 热更新失效与 6 倍客户端连接开销。
2. **零侵入 MCP 工具中台与身份透传**：基于 MCP Streamable HTTP 封装课程查询、优惠券预下单与知识检索工具；通过纯 ASGI 中间件 + `contextvars` + MCP 客户端拦截器，将用户 JWT 与全链路 `X-Request-Id` 从大模型可见的 Tool Schema 中彻底剥离并下沉至 HTTP Header 隐式透传，消除 Token 落盘泄露与 Prompt 注入风险。
3. **高并发全异步运行时与流式状态自愈**：全链路异步化改造（SQLAlchemy 2.0 `AsyncEngine`、`redis.asyncio`、池化 `httpx.AsyncClient`）；以「本地 `asyncio.Event` O(1) 内存检测 + Redis Pub/Sub 跨副本广播」取代逐 Token 同步轮询 Redis；实现 Checkpointer **悬空 `tool_calls` 自动闭合自愈**与工具对无损裁剪，根治流式中断导致的会话永久 `400` 损坏问题。
4. **多级混合 RAG 引擎与本地模型并发治理**：构建「BM25 高频问答短路召回 + Milvus 父子块双路混合检索（BGE-M3 稠密/稀疏向量）+ CrossEncoder（BGE-Reranker）精排 Top-M」漏斗架构，集成 BERT 意图分流与 HyDE/子查询/回溯自适应检索策略；通过 `ModelRegistry` 懒加载单例消除双倍加载（节省 ~5GB 内存），并以 `asyncio.Semaphore` + 有界线程池保护高并发推理稳定性。
5. **多租户安全与长连接网关高可用**：升级 RSA-2048 公钥内存缓存验签，将网关鉴权顺序前置（`-100`）防止未授权流量打空限流桶并升级为 `appId:userId:path` 细粒度限流；拆分 SSE 长连接与普通 REST 路由的 Resilience4j 超时熔断策略，修复网关请求头伪造、Tomcat `ThreadLocal` 串号及跨用户会话越权（IDOR）。

---

## 二、 1～2 分钟项目开场介绍（黄金口述话术）

> **① 一句话业务定位（20 秒）**  
> “这个项目是在线教育平台配套的企业级多租户 AI 智能体中台，用来支撑智能选课推荐、课程咨询、优惠券试算预下单和学习论坛异步自动回帖。因为原业务底座是 Java Spring Cloud 微服务，而 AI 生态在 Python 侧，所以我们设计了一套 **Java 与 Python 双向闭环的跨语言四层架构**。”
>
> **② 四层架构清晰展开（40 秒）**  
> * **第一层（接入与防腐层）**：前端请求先过业务网关（`tj-gateway`）鉴权，进入 `tj-aigc`（Java BFF 防腐层），再经独立的多租户开放网关（`agent-center-gateway`，负责租户级 RSA-2048 验签、细粒度限流和差异化熔断）转发至 Python 中台；
> * **第二层（编排中台 `agent-center`）**：支持双模编排——默认走低延迟的 LangGraph 进程内子图路由（`1001`），也支持配置化切换基于 Google A2A 协议的分布式多智能体协同（`1003`）；MySQL 存会话元数据与归属关系，PostgreSQL（LangGraph Checkpointer）存多轮消息与图状态快照；
> * **第三层（标准工具层 `agent-center-mcp`）**：所有外部动作通过 MCP Streamable HTTP 协议标准化封装，反向回调后端业务网关（`tj-gateway`）查课程、算优惠预下单，并返回结构化卡片事件（`1003`）给前端渲染；
> * **第四层（混合 RAG 引擎 `edu-rag`）**：融合 BM25 高频问答库、Milvus 父子块双路混合检索（BGE-M3 稠密 + 稀疏向量）与 CrossEncoder 重排精排 Top-M。
>
> **③ 主动抛出 3 个工程亮点“钩子”（30 秒）**  
> “在把项目打磨到生产级标准时，我重点攻克了三个典型线上难题：一是**流式中断与 Checkpointer 悬空 `tool_calls` 自动自愈**；二是**跨语言 MCP 的 HTTP Header 隐式鉴权与多租户防越权**；三是**多跳 SSE 网关超时防攒包与本地 PyTorch 模型高并发治理**。”

---

## 三、 一面高频技术深挖 Q&A（10 题）

### Q1：已有 LangGraph 进程内子图路由（`1001`），为何还引入 Google A2A（`1003`）和 MCP？是否过度设计？
* **MCP 解决“工具复用与解耦”**：课程查询、预下单、RAG 检索属于原子业务能力，通过 MCP 协议标准化后，任何 Agent 都能即插即用，不必在编排代码里硬编码下游 HTTP 接口。
* **1001 与 1003 双模并存解决“性能与扩展性的权衡”**：
  * `1001`（进程内子图）少一次网络 RPC 和序列化开销，延迟最低，作为当前主力默认模式；
  * `1003`（A2A 协议）用于未来跨团队、独立技术栈/独立扩缩容的垂类智能体接入，在 `tj-aigc` 通过 `ac.default-agent-id` 即可零代码切换。
  * 落地时将原本 5 进程 5 端口的 `agent-center-a2a` 收敛为**单 ASGI 进程多路由挂载**（`/recommend`..`/unknown`），既支持轻量化部署，也保留 `--agent` 独立拆分能力。

---

### Q2：为什么会话状态拆成 MySQL 和 PostgreSQL（Checkpointer）两套库？各自存什么？
* **职责分离**：
  * **`agent-center` 的 MySQL（`chat_session`、`app_info` 表）**：存储轻量级关系元数据——`session_id`（唯一索引）、归属 `user_id`、`agent_id`、会话标题 `title`、时间分组字段及租户应用凭证（SHA-256 哈希）。
  * **PostgreSQL（LangGraph `AsyncPostgresSaver`）**：存储完整的图执行状态快照（`RouteState` / `A2AState`）以及多轮 `HumanMessage` / `AIMessage` / `ToolMessage` 序列。
  * *（注意区分：`edu-rag` 侧的 MySQL 才存高频问答知识库 `jpkb` 表，不要说混！）*
* **拆开的原因**：左侧“历史会话列表查询（按当天/30天分组）、改名、多租户权限校验”是高频轻量查询，查 MySQL 索引极快，无需反序列化 PostgreSQL 里庞大的图状态快照；而 LangGraph 官方原生异步持久化生态深度绑定 PostgreSQL。

---

### Q3：流式对话中，如何低延迟、高并发地实现多副本 `/chat/stop` 停止生成？
* **原痛点**：早期实现每输出一个 Token 就用同步 `redis.exists()` 查一次停止标记——500 字回复产生 500 次同步阻塞网络 RTT，直接拖垮 FastAPI 事件循环。
* **生产级方案（`CancellationManager`）**：
  1. **单机 O(1) 零 I/O 检测**：流式任务启动时在进程内字典 `dict[(agent_id, session_id) -> asyncio.Event]` 注册一个内存事件；每吐一个 Token 仅做 O(1) 内存 `event.is_set()` 判断，**生成期间零 Redis 网络请求**。
  2. **多副本跨节点广播**：当对话长连接落在实例 A，但用户的 `/chat/stop` 被负载均衡路由到实例 B 时，实例 B 除了尝试置位本地事件，还会向 Redis Pub/Sub 频道（`agent_center:stop`）发布停止消息；所有实例后台协程订阅该频道，实例 A 收到后立即 `event.set()` 触发 `stream.aclose()` 中断生成，并在 `finally` 中清理事件防内存泄漏。

---

### Q4：工具调用中途用户点击停止或断网，Checkpointer 会出现什么严重 Bug？如何自愈？
* **故障根因**：OpenAI / DashScope 等大模型协议严格规定——对话历史中只要出现带 `tool_calls` 的 `AIMessage`，紧随其后**必须**有对应 `tool_call_id` 的 `ToolMessage`。若模型刚写入 `AIMessage(tool_calls=...)` 到 Checkpoint，工具尚未返回就被用户取消/断流，该线程会永久残留未配对的 `tool_calls`，导致后续所有提问均触发 `400 BadRequest: unmatched tool_calls`（会话永久变砖）。
* **解决方案（`heal_dangling_tool_calls` + 无损裁剪）**：
  1. **执行前自愈**：每次调用 `graph.astream()` 前先 `await graph.aget_state(config)` 读取最新快照，检查末尾 `AIMessage` 是否存在未配对的 `tool_call_id`；若有，通过 `await graph.aupdate_state(config, {"messages": synthetic})` 注入合成的 `ToolMessage(content='{"cancelled": true}', tool_call_id=...)` 闭合状态机。
  2. **上下文窗口无损裁剪（`trim_history`）**：限制最近 20 条消息防上下文超限，且裁剪起点若恰好落在孤立 `ToolMessage` 上会自动向后跳过，保证工具调用对永远成对完整。

---

### Q5：为什么绝不能把 `user_token` 放进 MCP Tool Schema 参数里？你们怎么做全链路身份透传？
* **不能放进 Tool Schema 的 3 个原因**：
  1. **污染上下文与篡改风险**：暴露给大模型既浪费 Token，又可能被模型幻觉瞎填或通过 Prompt 注入篡改；
  2. **敏感凭证落盘泄漏**：Tool Calling 参数会被持久化进 LangGraph Checkpointer、Trace 链路与报错日志，导致用户 JWT 明文泄漏；
  3. **违背关注点分离**：鉴权属于传输层元数据，不应与业务入参耦合。
* **生产级隐式透传链路**：
  1. `tj-gateway` 用 RS256 验签前端用户 JWT，注入可信 `user-info` 与 `token-info`；
  2. `tj-aigc` 通过 Feign `RequestInterceptor` 和池化 `WebClient` 将 `X-User-Id`、`X-User-Token`、`X-Request-Id` 写入 HTTP Header；
  3. `agent-center` 纯 ASGI 中间件提取上述 Header 存入 Python `contextvars`；
  4. 调用 MCP 时，工具函数签名**彻底删除 `params` 参数**，由 `MCPToolCallRequest` 拦截器从 `contextvars` 读取并写入出站 HTTP Header（`X-Internal-Token`、`X-User-Token`、`X-Request-Id`）；
  5. `agent-center-mcp` 的 `InternalAuthMiddleware` 校验内部令牌后还原至 `contextvars`，再由池化 `AsyncHttpClient` 自动附带 `Authorization` 反向回调 `tj-gateway`。

---

### Q6：如何保障多租户安全与交易链路风控？防止越权和大模型幻觉？
* **网关层防头伪造**：`tj-gateway` 的 `AccountAuthFilter` 在最顶层（包括白名单路径）**无条件剥离外部客户端伪造的 `user-info` 与 `token-info` 请求头**，防止攻击者伪造 `user-info: 2` 免密接管任意账号；`UserInfoInterceptor.afterCompletion` 同步清理 `UserContext` 与 `TokenContext`，根治 Tomcat 线程池 JWT 串号。
* **中台层防跨用户越权（IDOR）**：`agent-center` 强制从可信 Header `X-User-Id` 获取用户身份（若 URL 路径/查询参数里的 `user_id` 与之一致性校验不通过直接 `403`）；所有 `/chat`、`/chat/stop`、`/session/*` 均校验 `(agent_id, user_id, session_id)` 归属权；LangGraph Checkpointer 的 `thread_id` 命名空间隔离为 `f"{agent_id}:{user_id}:{session_id}"`。
* **工具层防路径穿越与越权写操作**：
  * 入参强校验（如 `course_id: int > 0`），拦截 `../../ts/orders/...` 路径穿越；
  * **人机协同（Human-in-the-Loop）**：预下单工具（`pre_place_order`）仅为只读试算预览，通过 SSE `1003` 事件返回结构化卡片，真正的确认下单和付款必须由用户在前端点击完成。

---

### Q7：混合 RAG（`edu-rag`）的召回架构是怎么设计的？解决什么检索痛点？踩过哪些坑？
* **三级漏斗混合召回**：
  1. **毫秒级 FAQ 短路（BM25 + Redis）**：高频标准问答直接走 MySQL + BM25 + Redis 缓存，毫秒级命中返回，节省向量计算与大模型费用。
  2. **父子块切分 + 双路混合检索（Milvus + BGE-M3）**：
     * *痛点*：文档切太大（1200 字）语义向量会被稀释导致召回不准；切太小（300 字）召回精准但上下文残缺。
     * *方案*：用 **300 字子块建索引、1200 字父块作为最终上下文**；用 BGE-M3 同时提取**稠密向量（语义泛化）**和**稀疏向量（专有名词/报错码/课程名精确匹配）**，在 Milvus 中通过 `WeightedRanker` 双路加权融合取 Top-K。
  3. **交叉编码精排（CrossEncoder）+ 自适应策略**：对去重后的父文档用 `BGE-Reranker-large` 交叉编码精排取 **Top-M**（注意不是 `top-p`！）；复杂查询结合 BERT 意图分类器与 HyDE（假设答案检索）、子查询拆解、回溯检索增强。
* **典型线上避坑细节**：
  * **生成器 `.strip()` 静默失败**：早期 HyDE/子查询策略误将流式生成器当字符串调用 `.strip()`，导致 100% 抛出 `AttributeError` 退化为空上下文；重构拆分了非流式同步补全 `llm_complete` 与流式生成 `llm_stream`。
  * **其他细节**：修复 `source_filter` 白名单防 Milvus 表达式注入、Reranker 同分比较 `Document` 对象引发的 `TypeError`、Redis `set_data(json.dumps)` 与 `get_answer` 未 `json.loads` 的序列化错配、以及 BM25 冷启动单元素元组未解包 Bug。

---

### Q8：FastAPI 托管本地几个 GB 的 PyTorch 模型（BGE-M3 / Reranker / BERT），如何优化内存加载与高并发推理？
1. **消除双倍加载（省 ~5GB 内存）**：严禁在模块顶层 `import` 时直接实例化模型（`uvicorn.run("app:app")` 会触发模块二次导入，导致 5GB 模型加载两份占满 ~10GB RAM）。统一通过线程安全懒加载单例 **`ModelRegistry`** 管理，在 FastAPI `lifespan` 中按需初始化，并自动检测 `cuda -> mps -> cpu` 设备（`RapidOCR` 同步收敛为单例）。
2. **防止阻塞异步事件循环**：PyTorch 推理属于 CPU/GPU 同步计算密集型任务，绝不能直接在 `async def` 协程中执行，必须通过 `loop.run_in_executor` 卸载到**有界 `ThreadPoolExecutor` 专用推理线程池**。
3. **防止高并发打爆 OOM / CPU 线程颠簸**：在推理入口加设 **`asyncio.Semaphore` 并发信号量闸门**严格限制同时进入模型的并发数，前端高频重复查询由 BM25 + Redis 缓存提前拦截，MySQL 同步升级为 SQLAlchemy 线程安全连接池（`pool_pre_ping=True`）。

---

### Q9：四跳 SSE 流式网关链路（`tj-gateway -> tj-aigc -> agent-center-gateway -> agent-center`）遇到过哪些线上坑？
1. **Resilience4j 默认 1 秒熔断误杀**：`agent-center-gateway` 配置了熔断器但漏配 `TimeLimiter`，默认触发 **1000ms 超时**，加载长会话历史或 TTFB 稍慢即超时熔断全站；且降级接口原返回 `HTTP 200 text/plain` 导致上游 Feign 反序列化崩溃。
   * *解法*：拆分 `/acs/chat`（长连接 SSE，放宽超时）与 `/acs/**`（普通 REST，配置 `15s` `TimeLimiter`），降级接口统一返回标准 **`HTTP 503` + `application/json`**。
2. **Tomcat Servlet 默认 30 秒掐断长流**：`tj-aigc` 因依赖 Servlet 版 `tj-auth-resource-sdk` 运行在 Tomcat 上，默认异步超时仅 30 秒，复杂推理到 30 秒必断流。
   * *解法*：配置 `spring.mvc.async.request-timeout: 180000`（180s），改用全局单例池化 `WebClient`，并给 `chatText` 的 `.blockLast()` 加上 60s 显式超时上限。
3. **反向代理缓冲区攒包（前端卡半天一次性蹦字）**：代理层默认攒满 4KB/8KB buffer 才下发，导致首字和小 Token 在缓冲区干等。
   * *解法*：全链路响应头透传 `X-Accel-Buffering: no` 与 `Cache-Control: no-cache`，SSE 流每 15s 输出 `: ping\n\n` 注释心跳保活。
4. **限流与鉴权顺序倒置**：原网关 `AuthFilter` 优先级 `1000` 排在限流器之后，恶意未授权流量会直接打空全局限流桶（自杀式 DoS）。
   * *解法*：`AuthFilter` 优先级提前至 **`-100`**，限流 Key 改为 **`appId:userId:path`** 实现租户/用户级隔离。

---

### Q10：流量增长 10 倍，Python AI 体系做多副本水平扩容时，哪些组件必须做分布式适配？
1. **会话状态（Checkpointer）**：绝不放本地内存，统一持久化到 PostgreSQL（`AsyncPostgresSaver`）。
2. **流式停止信号（`/chat/stop`）**：依赖 **Redis Pub/Sub** 跨节点广播，避免请求落到非连接持有节点失效。
3. **A2A `TaskStore` 与 `AgentCard.url`**：进程内 `BoundedTaskStore` 需切换为 **Redis / 数据库共享 `TaskStore`**（或网关按 `task_id` 做一致性哈希）；`AgentCard.url` 必须指向统一网关/负载均衡域名（`A2A_PUBLIC_BASE_URL`），绝不能硬编码 `127.0.0.1`。
4. **分布式 ID 与优雅上下线**：Snowflake `worker_id` 结合主机 Hash + `pid` / `WORKER_ID` 环境变量防冲突；容器采用 `exec` 启动确保接收 `SIGTERM`，停机严格按 **Nacos 注销摘流 → 排空活跃流 → 销毁 Agent → 关闭连接池** 顺序执行。
5. **RAG 重型计算层独立拆分**：将 BGE-M3 / Reranker 抽离为独立的 GPU 模型推理服务（如 TEI / Triton / vLLM），让 `edu-rag` 业务节点保持无状态轻量水平扩容；BM25 语料更新通过 Redis 版本号或 Pub/Sub 通知各副本热刷新。

---

## 四、 二面场景设计 + 手撕代码压轴题

### 题目：为天机 AI 助教新增高风险写操作「课程订单退款申请（`apply_refund`）」
> 场景：用户说 *“帮我把昨天买的 Java 课退掉，买错课了”*，AI 核对订单与 7 天无理由规则，经用户确认后真正调用 `POST /ts/orders/{orderId}/refund` 发起退款。

### 1. 编排与人机协同（两层硬隔离，防大模型幻觉乱退款）
* **读写工具分离**：先调只读预检工具 `prepare_refund(order_id, reason)` 校验订单归属、退款资格和可退金额，生成带 **5 分钟 TTL** 的确认票据（`refund_ticket`）存 Redis，通过 SSE `1003` 事件下发**退款确认卡片**（严禁物理删除金融单据，采用状态机 `PENDING -> CONFIRMED / CANCELLED / EXPIRED`）。
* **二次确认执行**：
  * **方案 A（推荐，最高风控）**：大模型**不直接持有**真实扣/退款写工具，用户点击前端确认卡片按钮后，由前端携带 `refund_ticket` 直调后端业务接口完成退款。
  * **方案 B（纯对话内确认）**：在 LangGraph 执行 `apply_refund` 节点前使用 **`interrupt(payload)`** 挂起图并持久化快照；下一轮用户输入明确同意才 `Command(resume={"approved": True})` 执行；若用户拒绝或切换话题，则 `resume={"approved": False}` 取消挂起状态并标记票据 `CANCELLED`。

### 2. 安全防越权与端到端幂等
* **纯净工具 Schema**：LLM 可见入参**只允许 `order_id: str` 和 `reason: str`**，严禁将 `user_id`、`user_token`、`session_id` 放入工具参数。
* **越权拦截**：`X-User-Token` 通过 HTTP Header 透传至 `tj-trade`，校验 `order.user_id == 当前登录用户`，不匹配直接 `403`。
* **并发与重试幂等**：单纯“先查后插”存在并发竞态漏洞！必须由 MCP 层生成确定性 **`Idempotency-Key: refund:{order_id}`** 请求头，配合交易库 **`UNIQUE KEY uk_order_id (order_id)`** 与订单状态机（`PAID -> REFUNDING -> REFUNDED`）；下游返回 `409 Conflict` 时幂等返回已有退款单号。

### 3. 核心手撕代码（MCP `apply_refund` 工具实现）

```python
import re
import orjson
from mcp.server.fastmcp import FastMCP
from ac_core.context import get_user_token
from ..app import MCPDeps, err_json, resolve_base_url

_ORDER_ID_RE = re.compile(r"^[0-9]{6,32}$")


def register(mcp: FastMCP, deps: MCPDeps) -> None:
    @mcp.tool()
    async def apply_refund(order_id: str, reason: str) -> str:
        """发起已获用户明确确认的课程订单退款申请（严禁未经用户确认直接调用）。"""
        # 1. 入参强校验：防路径穿越与非法原因
        if not isinstance(order_id, str) or not _ORDER_ID_RE.match(order_id.strip()):
            return err_json(400, "invalid order_id format")
        if not isinstance(reason, str) or not (2 <= len(reason.strip()) <= 200):
            return err_json(400, "reason length must be between 2 and 200")

        # 2. 身份前置校验：仅从 Header 上下文读取，绝不放进 Tool Schema
        if not get_user_token():
            return err_json(401, "unauthorized: please login first")

        # 3. 确定性幂等键 + 池化异步回调后端业务网关
        oid = order_id.strip()
        base_url = await resolve_base_url(deps, "gateway-service", deps.config.get("downstream.tj-gateway-url"))
        url = f"{base_url}/ts/orders/{oid}/refund"
        try:
            resp = await deps.http_client.post(
                url,
                json={"reason": reason.strip()},
                headers={"Idempotency-Key": f"refund:{oid}"},  # X-Request-Id / Authorization 自动透传
            )
        except Exception:
            # 写操作超时不确定结果，绝不盲目自动重试，提示用户查订单状态
            return err_json(503, "refund service timeout, please check order status before retrying")

        # 4. 结构化业务状态映射
        if resp.status_code == 401:
            return err_json(401, "unauthorized: please login first")
        if resp.status_code == 403:
            return err_json(403, "forbidden: order does not belong to current user")
        if resp.status_code == 409:
            return orjson.dumps({"orderId": oid, "status": "ALREADY_SUBMITTED", "data": resp.json().get("data")}).decode()
        if resp.status_code >= 400:
            return err_json(resp.status_code, "refund rejected by trade service")

        data = resp.json().get("data") or {}
        return orjson.dumps({"orderId": oid, "refundId": data.get("refundId"), "status": "PROCESSING"}).decode()
```

> **面试加分口述**：写完主动补充一句——*“写操作超时时不能无脑自动重试（除非显式带了 `Idempotency-Key` 且下游保证幂等），否则网络超时但服务端已落库的情况下盲目重试会造成资金风险，因此这里捕获异常后直接返回 503 提示先查订单状态。”*

---

## 五、 面试前 5 分钟速记卡

### 1. 必避的 5 个口误
| 容易说错 ❌ | 正确精准表述 ✅ |
| :--- | :--- |
| RAG 精排取 `top-p` | RAG 精排取 **`Top-M` / `Top-N`**（`top-p` 是 LLM 核采样参数） |
| `agent-center` 的 MySQL 存高频问题 | `agent-center` MySQL 存**会话元数据/标题/租户表**；`edu-rag` MySQL 才存**高频问答库（`jpkb`）** |
| MCP 反向回调“前端业务网关” | MCP 反向回调**后端业务网关（`tj-gateway`）** |
| 工具入参传 `user_id` / `token` | 工具入参**仅保留纯业务字段**，身份与 Trace 一律走 **HTTP Header + `contextvars`** 隐式透传 |
| 用户不确认就 `DELETE` 退款记录 | 资金单据**不做物理删除**，用 Redis **TTL 过期**或数据库**状态机**（`PENDING -> CANCELLED/EXPIRED`） |

### 2. 关键数字与组件锚点
* **4 个核心 Python 服务**：`agent-center (:18089)`、`agent-center-a2a (:3600)`、`agent-center-mcp (:18099)`、`edu-rag (:18077 / :8000)` + 共享异步底座 `packages/ac-core`。
* **Java 双网关 + BFF**：`tj-gateway (:10010)`、`tj-aigc (:8094, 180s 异步流超时)`、`agent-center-gateway (:10086, AuthFilter order=-100, REST 15s TimeLimiter, 503 JSON 降级)`。
* **关键指标**：父子块 `300 / 1200` 字、SSE 心跳 `15s`、JWT 升级 **RSA-2048**、消除双倍加载节省 **~5GB RAM**、本地 `asyncio.Event` 实现流式吐字期间 **0 次 Redis 轮询**。
