# 多伦多招聘扫描

[打开 GitHub Actions](https://github.com/brucexjin-eng/director----job----sweep/actions/workflows/daily.yml)，选择最近一次成功运行，在页面底部 Artifacts 下载 Toronto-jobs 压缩包。下载需要登录 GitHub。时间为多伦多每天 08:00，自动处理夏令时，GitHub 可能延迟。也支持 Run workflow 和 main 推送。长期无活动的公开仓库可能在 60 天后被 GitHub 暂停定时任务，可在 Actions 重新启用。

只在公开仓库的标准 ubuntu-latest 上运行，使用公开招聘源，无 API 密钥、收费服务或充值步骤。只读仓库权限。工作流不投递简历，不发送消息。所有生成文件应视为公开信息。

## 阅读报告

- jobs.csv 列出当天仍能读取、30 天窗口内的候选职位、官方 JD 和判断依据。按 JD URL 去重。board_employer_ids 表示关联的招聘板，不证明实际雇佣法人。集团职位需打开原文确认。
- review.csv 是证据较弱的初筛结果，不计入 jobs。英文规则查找交易、流动性、资金管理、融资、定价、业务发起、资本配置和商业决策等职责，以及执行、审批、管理、谈判、建议或直接支持决策的语句。无职级硬限制。地点按 GTA 城市名或加拿大 Remote 标签筛选。文本判断有误报和漏报，尤其是多地点、法语、地域限制、非标准职位名称和实际授权范围。
- coverage.csv 保留全部 1,549 个 ID。unmapped 无已确认入口，unsupported 缺适配器，failed 未取得可解析列表，partial 仅完成部分请求，listed 表示已读列表且计划内请求未报告错误。失败不代表没有招聘。board_members 是共享该入口的 ID 数，不能把共享行 matches 相加。
- summary.json 的 listed_pct 按 listed ID 数除以 1,549 计算，不能解释为逐条 JD 全文覆盖率。SuccessFactors 和 Workday 先按地区和宽泛金融类标题筛选，再读详情。静态 HTML 仅匹配已知路径，可能漏掉动态加载或外部链接。Greenhouse、Lever 用完整列表，SuccessFactors、Workday 分页。网络超时或临时错误最多请求三次。
- discovery.csv 记录轮换检查的 Greenhouse 候选入口。每日运行最多查询 40 个名称推导的公开板标识。同名不能证明归属，needs_review 必须从公司官网核实后才可加入 mappings.csv。没有自动确认其他 ATS 的机制。

按多伦多日历含今天和前 29 天。posted 使用源日期（Workday 使用 startDate），缺失时 first_seen 取首次看见链接的日期，可能包含更早发布的职位。当天消失的职位不留在候选表。SQLite 保存最近 30 天列表 URL 快照和首次发现记录，GitHub Cache 跨运行恢复，缓存被清除会重置首次发现时间和发现队列。每次运行的报告独立保留 30 天。源站故障时请查阅前几日的报告。

## 维护和复现

原始 employers_public_v4.csv 不修改。mappings.csv 按现有 employer_id 补充或覆盖入口，名录来源页不能当招聘页。相同招聘板使用相同 URL 和适配器。Workday 填无语言前缀的站点，新增租户须在 boards.py 核对加拿大国家筛选字段。禁止将求职者资料放进公开文件。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python sweep.py
python discover.py
```

使用 Python 3.12，在项目根目录运行。输出到 out/，本地历史在 history.sqlite。测试使用固定响应，不访问网络。任一运行都应同时检查 summary 和 coverage，工作流成功不代表所有公司都被覆盖。
