# 第 8 组最终实现 · 工程入口

本学期按[最终技术实现预期方案](docs/最终技术实现预期方案.md)实施。用户资料由前端显式保存至 MySQL，查询使用单次请求和固定工作流。

八个阶段的交付、验收和待选方案见[开发路线图](docs/开发路线图.md)。

## 目录导航

| 目录 | 内容 |
| --- | --- |
| `backend/` | FastAPI、职位查询、用户资料和早期演示接口 |
| `retrieval/` | 公文提取、索引构建和检索 |
| `ops/` | 本地服务启动命令 |
| `web/` | 网页、样式和浏览器脚本 |
| `domain/` | 职位字段与报考资格的共用校验规则 |
| `ingest/` | 采集、解析、入库和更正命令 |
| `database/` | 开发库建表 SQL 和 MySQL 读写 |
| `config/sources/` | 各招录项目的入库配置 |
| `docs/` | 开发路线图和技术方案 |
| `tests/` | 可重复运行的测试 |
| `data/` | 本地原件、解析结果和验收产物 |

以下命令从工程根目录执行。

合并前运行 `python -B -m pytest -q -p no:cacheprovider`。GitHub 工作流使用同一命令。测试校验主导航、项目列表、公告链接、模块依赖和现有查询行为。新增或调整招录项目时，修改 `config/sources/`，职位页、公文页和公告菜单会读取同一份项目配置。

## 第一阶段采集

执行 `python -m ingest.collect_sources <官方公告URL>`。程序归档公告 HTML 和页面上直接链接的表格、文档或压缩附件。每次运行在 `data/raw/manifests/` 写一份 JSON 清单，包含下载时间、原始及最终 URL、原文件名、SHA-256、存储路径和失败项。相同内容复用 `data/raw/objects/` 中的原件。任何下载失败或没有找到附件时，命令返回非零退出码。原件和清单留在本地采集目录。

首批资料使用[市场监管总局 2027 年度职位公告](https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/rss/art/2026/art_69d27e41d39b4186bb2b10a7dbef2a0a.html)。公告页同时含旧路径 XLS 链接和当期 XLSX，复跑时指定当期格式。

```powershell
python -m ingest.collect_sources 'https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/rss/art/2026/art_69d27e41d39b4186bb2b10a7dbef2a0a.html' --suffix .xlsx --output data/raw/samr-2027
```

`python -m ingest.discover` 从 `config/source_directories.json` 配置的官方栏目识别招录候选。增加 `--refresh-registered` 后，已配置项目会继续下载、解析、校验哈希并入库。新项目会列出原始公告供配置字段适配器。本次实测在[首都之窗公务员招考栏目](https://www.beijing.gov.cn/gongkai/rsxx/gwyzk/)发现四条候选，其中两条登记批次自动重跑且职位数保持稳定。

## 第二阶段解析与校验

安装 `requirements.txt` 中的依赖后，将上一步输出的成功清单路径传给解析器。

```powershell
python -m ingest.parse_positions <采集清单路径> --output data/staging/samr-2027.json
```

输出保留公告地址、附件 URL、哈希、工作表和原始行号，以及原始单元格字段、标准职位字段和资格组。每组同时保留总学历要求及对应专业段落。本科、研究生专业按原表对应关系入组。专业明确不限和空白分别记录。含错误的批次会报告异常并返回非零退出码，后续入库只消费通过校验的批次。

实际验收为原表 `sheet` 第 3–14 行。共 12 个职位、12 个招录名额、17 个资格组，其中 5 个职位分别列出本科和研究生组。用两份成功采集清单解析，输出完全一致。第 7 行中，本科的 `0301法学类` 和研究生的 `0301法学` 保留在各自资格组。

市监总局 XLSX 职位表结构的后续适配见下方京考示例。新增入口和格式的规则见[开发路线图](docs/开发路线图.md)。

## 第三阶段 MySQL 导入与查询

用 `mysql` 客户端在开发实例中执行 [schema.sql](database/schema.sql)。该脚本在空的 `公务员报考_第8组_开发` 库初始化，用于与第二次提交的课程库隔离。程序默认连接 `127.0.0.1:3306`，通过 `GROUP8_DB_HOST`、`GROUP8_DB_PORT`、`GROUP8_DB_USER`、`GROUP8_DB_PASSWORD` 和 `GROUP8_DB_NAME` 配置连接。

```powershell
python -m ingest.import_positions load data/staging/samr-2027.json --config config/sources/samr_2027_import.json
python -m ingest.import_positions show '中央机关及其直属机构2027年度考试录用公务员' '北京市' '国家市场监督管理总局' '200110011001'
```

导入配置注明项目、公告和机关，适用于首批市监总局数据。相同附件 URL 与哈希重跑时跳过。如果同一 URL 的内容或归属变更，导入会回滚并提示核对版本。查询可返回资格组、各组已核对的专业，以及职位原表的 URL、文件校验值和工作表。在工作表内以职位代码查找。

首次导入职位前先初始化专业目录。将官方原件放在 `data/raw/major-catalog/` 后运行 `python -m ingest.import_major_catalog`。同一命令在已有测试库中会逐条重核资格专业关联与核验状态，保留原文。文件名及下载说明如下。

| 保存文件名 | 官方原件 |
| --- | --- |
| `undergraduate-2026.pdf` | [教育部普通高等学校本科专业目录（2026年）附件](https://www.moe.gov.cn/srcsite/A08/moe_1034/s3882/202604/W020260427440749576927.pdf) |
| `graduate-2022.pdf` | [国务院学位委员会、教育部研究生教育学科专业目录（2022年）附件](https://www.moe.gov.cn/srcsite/A22/moe_833/202209/W020220914572994461110.pdf) |
| `vocational-2026.docx` | [学信网转载的教育部职业教育专业目录（2026年7月更新）](https://xz.chsi.com.cn/xz/zyts/202607/20260729/2293872806.html)，使用更新版 DOCX |

专业表包含学历层次、专业代码、学科大类和专业名称。目录出处见上方官方原件。导入先核对原件的文件校验值、条目数和复合键唯一性，再一次性写入专业目录并重核已有资格。导入时保留政策原文，按学历层次和专业代码核对，只有专业名时在适用学历范围内做唯一名称匹配。本科的 `0301` 是法学类，研究生的 `0301` 是法学。两个目录使用各自的官方名称。研究生公告中的二级学科或专业方向如未列入国家目录，仍可按公告原文检索，页面提示向招录机关核验。

## 第四阶段查岗页面

在本目录执行 `python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000`，浏览器打开 http://127.0.0.1:8000 。接口说明见 /docs。运行验收用 `python -m pytest -q`。新环境建议 Python 3.13，创建虚拟环境后执行 `python -m pip install -r requirements.txt`。

默认读取第三阶段的 MySQL 开发库。若需要离线演示，先连接开发库执行 `python -m backend.positions` 导出本地快照，再在启动服务的 PowerShell 中设置 `$env:GROUP8_SOURCE='snapshot'`。页面右上角显示当前数据来源。收藏只保存在当前浏览器。

## 已接通的路径

页面用 `GET /api/positions` 查询国考与京考。专业输入职位表中的完整名称或代码，学历和专业须在同一条件组命中。查找职位代码 `200110011001`，输入本科、法律时应为空，改为硕士、法律后应命中研究生组。原表通过工作表和职位代码回查。本科专业可命中目录明确所属的专业类，例如法学 `030101K` 命中法学类 `0301`。未核验的原文命中在详情里单独提示。原 `POST /api/search` 保留为虚构数据回归用例。

页面的「更多条件」可展开，基础和更多条件共用「查找职位」及「重置筛选」。支持招录机关、用人部门、机构性质、招录人数下限、职位类别、职位层级、本人政治面貌及已有基层经历月数。政治面貌和基层经历与学历、专业在同一资格组核对。遇到应届身份等文字要求时，查看原表及详情。

职位类别表示招录对职位的分类，职位层级表示职位所处的机关或基层层次。两列来自已核对含义的来源映射，配置在 `config/sources/*_import.json` 的 `position_fields` 中。原表不提供可对应的值时保留空值。新增来源先映射到现有业务字段，其他字段随原件及解析结果留档。增加正式列以通用业务规则和查询需求为依据。

旧工程开发库执行 `python -m database.migrate` 和 `python -m ingest.import_major_catalog`，再用 `python -m ingest.refresh --archived-only --with-central` 从已核对原件补齐职位类别和层级。迁移统一公文的 `文件校验值` 列，删除空置的职位考试项目和职位公文的源行号，将 `资格专业` 原表重命名为 `资格专业要求` 并保留原数据与键。初始化空库直接执行建表 SQL 和登录表 SQL。

## 关系库验收

| 招录项目 | 原件 | 职位数 | 可抽查的字段映射 |
| --- | --- | ---: | --- |
| 市监总局 2027 国考 | XLSX、HTML 公告 | 12 | 部门代码、用人司局、工作地点、落户地点、学历分段 |
| 2026 京考 | XLSX、HTML 公告、两份 PDF | 1,690 | 单位名称、职位层级、职位类别、其它条件、招考人数 |
| 2027 京考 | XLS、HTML 公告、DOCX 指南 | 1,446 | 五张职位工作表、名称后附括号专业代码、备注及来源行 |

京考职位表未单列工作地点，库中保留空值。页面明确显示机关地区，北京可以用于地区检索。PDF 以公文元数据和哈希入库，正文提取留到后续检索阶段。

```powershell
python -m ingest.collect_sources 'https://www.beijing.gov.cn/gongkai/rsxx/gwyzk/202511/t20251110_4267508.html' --suffix .xlsx --suffix .pdf --output data/raw/beijing-2026
python -m ingest.collect_sources 'https://www.beijing.gov.cn/gongkai/rsxx/gwyzk/202611/t20261109_4938196.html' --suffix .xls --suffix .docx --output data/raw/beijing-2027
python -m ingest.parse_positions <京考采集清单> --adapter beijing --output data/staging/beijing-2026.json
python -m ingest.import_positions load data/staging/beijing-2026.json --config config/sources/beijing_2026_import.json
```

2027 批次替换为对应年份的清单、输出文件和配置即可。所有批次在同一 MySQL 库验收。可以按下列操作复查。

1. 选 2026 京考，关键词填「财会 管理」，地区北京、学历硕士，验收返回 83 条。关键词按空格拆分为同时满足的条件。「财会」按维护的别名同时查财务、会计和审计。SQL 用参数化的 `LOCATE` 实现子串检索。
2. 搜索职位代码 `119900101`，查看单位、岗位职责、其他条件和原表工作表。搜索 `200110011001`，做本科与硕士的同组匹配反例。
3. 重跑同一批次，确认职位数量稳定。已核对的逐职位更正用 `python -m ingest.revise_positions <更正清单.json>` 应用。清单含 `project`、`url`、`sha256`、`title` 和 `changes`，每项含 `region`、`agency`、`code`、`expected`、`replace`。旧值与新值可使用 `title`、`duties`、`location`、`vacancies`，招录人数为 0 的职位退出搜索结果。更正保留原职位表来源。整批回滚和重复提交已用模拟更正验证。
4. 本地验收可将两个不同验收令牌配置为 `GROUP8_PROFILE_TOKENS` 中的 JSON「账号 → 令牌」。使用 `GET /api/profile` 和 `PUT /api/profile` 以及 `Authorization: Bearer <令牌>` 验证资料读写、双账号隔离和无效专业关联回滚。存储字段见 API 文档。

## 公文检索验收

主导航的「公文检索」打开 `/documents`。右上角「招录公告」按项目列出官方公告链接。

在新工作区先按上文采集三个职位批次，再单独归档国考总公告。

```powershell
python -m ingest.collect_sources 'https://www.yuli.gov.cn/xjylx/c110970/202610/7134145f81fd4f98b6de2380cdbeadc0.shtml' --announcement-only --output data/raw/central-2027
```

```powershell
./ops/Start-Retrieval.ps1 -Prepare
python -m retrieval.build_index
python -m retrieval.build_vectors
python -m retrieval.evaluate
```

启动脚本使用 PowerShell 7，要求已安装 Ollama。首次准备会校验 Qdrant 1.20.3 官方 Windows 发布件并用 Ollama 下载 Qwen3 Embedding 0.6B。Qdrant 默认使用 `127.0.0.1:6333`，Ollama 使用 `127.0.0.1:11435`。程序、模型和日志位于 `data/runtime/`。为避免 Windows 长路径影响 Qdrant 写入，脚本把本地可重建的向量数据放在 `%TEMP%/zx-qdrant-<工作区标识>/`。如果临时目录被清理，重新运行向量构建命令。后续启动可以省略 `-Prepare`。应用读取 `GROUP8_QDRANT_URL`、`GROUP8_OLLAMA_URL` 和 `GROUP8_EMBED_MODEL`，默认值对应上述启动脚本。

索引从归档 HTML 公告、PDF 和 DOCX 提取公文片段，核对原件 SHA-256 后写入 `data/index/documents.json`。Qdrant 集合按语料和模型版本命名，并以项目建立过滤索引。构建核对各项目条数后切换活动别名。同一版本可以直接重跑。结果可定位到公告章节、PDF 页码或 Word 正文段落。更新归档后重新执行两个构建命令。

页面可选择关键词、语义或混合检索。混合检索将 BM25 和 Qdrant 两组排序融合，语义服务失败时显示关键词回退状态。语义模式会明确返回服务不可用。验收命令对照六道标注了目标证据的问题，报告三种模式在前五条结果中的命中情况，并检查项目隔离。

初次检索验收覆盖 3 个招录项目、6 份公文和 285 条片段。重跑复用同一集合。六道验收题的前五条命中分别为关键词 5/6、语义 6/6、混合 6/6，未发现跨项目结果。随后补入 2027 京考的 DOCX 报考指南，当前语料为 7 份公文、487 条片段。

## 政策问答验收

在「公文检索」中切换到「政策问答」。选定招录项目后，后端先查五条候选片段，再让本地生成模型选择能回答问题的连续摘录。服务端逐条校验引用编号和原文，再用独立请求判断这些摘录能否回答原问题。引文的项目、链接与页码均来自索引。依据不足、引用不通过或模型停用时，页面展示对应状态和可人工核对的候选公文。

复用本机 Ollama 已安装的 `qwen3:4b`。独立的向量服务仍使用项目启动脚本。在运行以下命令前，启动用户的 Ollama 并确认 `ollama list` 中有 `qwen3:4b`。

```powershell
./ops/Start-Retrieval.ps1
$env:GROUP8_POLICY_OLLAMA_URL = 'http://127.0.0.1:11434'
$env:GROUP8_POLICY_MODEL = 'qwen3:4b'
python -m backend.evaluate_policy
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

若生成模型已装在项目 Ollama 实例内，直接配置 `GROUP8_POLICY_MODEL` 即可。移除该变量可停用生成模型，职位查询和公文检索仍可独立使用。更换生成模型无需重建 Qdrant 索引。验收命令检查六道标注题是否摘出目标条款，并用两道无充分依据的问题复查拒答。

本机 `qwen3:4b` 的最新验收通过 8/8。六道有据题均找到对应条款，两道无据题均提示依据不足。2027 京考费用减免以新增的官方 Word 指南为据。京考行测题验证了当生成摘录未通过逐字校验时，可以从已有片段截取真实原文，核验能回答问题后再展示。

## 文件归档与清理

- `tests/` 保存可复跑的测试源码。运行 `python -B -m pytest -q -p no:cacheprovider`。
- `data/raw/<来源>-<年度>/` 保存官方原件及采集清单。 `data/staging/` 保存解析结果和预览快照，按来源和年份命名。运行日志与服务临时文件放进 `data/runtime/`。
- 需要保留的验收材料按任务和日期在 `data/archive/` 下按需归档，迁移前核对已有文档和验收链接。
- 清理先列出文件、来源和引用。相同内容的重复 JSON 比较哈希。临时 MySQL 目录确认无运行实例及业务库，取得删除确认后使用精确路径处理。官方原件、已交作业和被引用的验收材料继续保存。
- Git 跟踪源码和可复跑测试。数据、安装环境、密钥、缓存和测试运行报告通过 `.gitignore` 排除。

## 一句话找岗与账号

职位页的「一句话找岗」把识别到的条件填到筛选表单。只有在点击「查找职位」后才执行原有的职位查询。输入「2026京考，北京，本科法学，想找财会职位」可复查。Windows 隔离库中，这组条件返回 12 个职位。并列选项和无法直接映射的条件可在表单里手工填写。

空库先执行 `database/schema.sql`，已有开发库追加执行 `database/auth.sql`。管理员交互式执行 `python -m ops.accounts <账号>` 创建账号或重置密码，密码至少 12 个字符，重置会立即撤销旧会话。登录后由「我的资料」保存学历、地区和已登记的专业代码。「用于本次查岗」只预填本次筛选。浏览器验收覆盖登录、保存、刷新后读回、带入筛选和退出。MySQL 验收同时覆盖两个账号隔离、非法专业事务回滚和密码重置撤销会话。

## Windows 本地运行

准备 Python 3.13、MySQL 8.0、PowerShell 7 和 Ollama，安装 `requirements.txt`。建表后按前文配置 MySQL 连接。以下命令使用经过核验的本机归档。新环境若需要从已登记的官方入口获取原件，移除 `--archived-only`。遇到内容版本冲突，导入保留旧版并提示核对。

```powershell
python -m ingest.refresh --archived-only --with-central
python -m retrieval.build_index
./ops/Start-Retrieval.ps1 -Prepare
python -m retrieval.build_vectors
$env:GROUP8_POLICY_OLLAMA_URL = 'http://127.0.0.1:11434'
$env:GROUP8_POLICY_MODEL = 'qwen3:4b'
$env:GROUP8_COOKIE_SECURE = '0'
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

`GET /health/live` 检查应用进程，`GET /health/ready` 检查职位库与公文索引。Windows 验收使用环回地址。通过 HTTPS 提供团队访问时使用默认安全 Cookie 或显式设置 `GROUP8_COOKIE_SECURE=1`。

## 单机容器部署

在装有 Docker Compose 的机器上，从工程根目录复制 `ops/deploy.env.example` 到 `ops/.env`，填写两个不同的高强度 MySQL 密码。应用只监听宿主机环回地址，MySQL、Qdrant 和 Ollama 只通过容器网络访问。团队共享时由目标主机配置 HTTPS 入口与访问权限。

```powershell
docker compose --env-file ops/.env -f ops/compose.yaml config --quiet
docker compose --env-file ops/.env -f ops/compose.yaml up -d --build --wait
docker compose --env-file ops/.env -f ops/compose.yaml exec ollama ollama pull qwen3-embedding:0.6b
docker compose --env-file ops/.env -f ops/compose.yaml exec ollama ollama pull qwen3:4b
docker compose --env-file ops/.env -f ops/compose.yaml exec app python -m ingest.refresh --with-central
docker compose --env-file ops/.env -f ops/compose.yaml exec app python -m retrieval.build_index
docker compose --env-file ops/.env -f ops/compose.yaml exec app python -m retrieval.build_vectors
docker compose --env-file ops/.env -f ops/compose.yaml exec app python -m ops.accounts team-a
```

四个命名卷分别保存 MySQL、原件与公文索引、Qdrant 向量及 Ollama 模型。发布后检查 `/health/ready` 返回 200，再用登录、查岗和公文问答走查。日志用 `docker compose --env-file ops/.env -f ops/compose.yaml logs` 查看。Windows 原生实例已验证 MySQL 重启后职位和资料保留。容器配置和镜像标签已检查，实际启动与卷持久化需在 Docker 主机复验。

## 接入顺序和模块边界

| 阶段 | 接口与依赖 | 验收门槛 |
|---|---|---|
| 采集 | 选定一个年度和官方入口。下载器产出原件、URL、下载时间、哈希；解析器产出行号和字段 | 同一文件重跑无重复，坏行能找到原件 |
| MySQL | [开发库 DDL](database/schema.sql)。先机关与项目，再登记公文、回填项目来源，随后写入职位、资格和关联。 | 重跑不重复，错误批次完整回滚，按完整职位键查回资格组和来源 |
| 向量库与 RAG | 已选独立 Qdrant 服务。公文片段保留项目、来源、版本和位置，关键词召回作对照。按项目与有效版本过滤，再把证据交给模型 | 对照已标注依据的问题，分别检查召回与答案引用；缺证据则追问或标待核验 |
| 固定工作流 | 后端按预设路径调用职位与证据函数。模型按需提取条件或解释证据 | 正常、空结果、非法参数、缺少依据均有明确输出 |
| 用户资料 | 前端显式提交，后端校验用户归属和字段，将用户与用户专业写入 MySQL | 保存后可读回，临时查询条件与已保存资料各自生效 |
| 前后端联调 | 每次提交当前问题、条件及所需项目或职位键，返回候选、回答、引用和待核验项 | 从页面走通查岗、查依据和补填资料后重新核对 |

## 你负责的三类工程决策

1. **定范围。** 选定一个招录年度、入口和一对可核验的职位表与公告。先写“正确答案应该是什么”，让 AI 负责字段映射、实现和测试。
2. **调参数。** 初始检索 top_k 取 3，用同一批问题对比取 3 段和 5 段证据的命中、干扰与耗时。条款优先保持完整，换 embedding 模型时重建索引。初始值待实测验证。
3. **决定是否通过验收。** 看输入、工具参数、原始输出、最终回答。能指出失败层、提出一项改动、说明用哪个反例复测，就是工程能力练习。每日以“方案选择、依据、实际结果、下一步”交接，可替代旧计划中的手工改代码环节。

首批资料已走通采集、解析、MySQL 导入、职位查询、公文向量索引、政策摘录、自然语言辅助筛选和登录后的资料持久化。全网发现、未知文件格式，以及公文更正逐条款的生效范围仍需扩大覆盖。
