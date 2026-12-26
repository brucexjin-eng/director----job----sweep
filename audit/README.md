# 招聘入口核验

[全表](all.csv) 按 employer_id 与主表和 [入口映射](../mappings.csv) 连接。[例外清单](exceptions.csv) 收录缺少入口或需要复核的 ID。[本轮来源](sources.csv) 逐家记录 246 条由公开招聘资料找到的筛查路径。batch1 至 batch5 和 recheck.csv 是历史快照。

本轮从 444 条映射开始，先录入 112 条加拿大公开清单匹配，再加 55 条 ATS 目录匹配，第三批补入 79 条。合计 690 个 ID、476 个不同网址。仍有 859 个 ID 未映射。每个 ID 单独保留，集团共用网址不代表所有关联法人在招。

|状态|ID 数|核验范围|
|---|---:|---|
|manual|204|此前从站点跟进过招聘内容。部分仅为顾问招募|
|group|83|共用 evidence 所指 ID 的招聘板|
|legacy_http|49|原非人工入口曾返回 HTTP 200，未验证完整职位列表|
|legacy_manual|51|原人工入口曾可访问|
|indexed|246|公开资料列出的招聘页或 ATS。本轮未能实时验证，全部使用 manual 并保留在例外清单|
|manual_nav|31|官网快照有招聘导航或说明，目标页未验证|
|legacy_home|19|旧映射仅确认过站点可访问|
|legacy_failed|7|原入口复核失败，保留原始记录|
|home_only|103|已登记网站，缺少可核实的招聘路径|
|unresolved|756|未确认适用入口，原因见 review_zh|

最后六类共 1162 个 ID。manual 由人工复查，不计为自动扫描成功。verified_endpoint 为既有字段名，实际证据等级须结合 status 判断。

## 复查方法

优先从 sources.csv 的 referring_page 跟进到 screening_url。核对品牌、雇佣法人、地区和职位详情，并检查是否存在重定向、失效或仅面向特定人群的页面。official_domain_reported、platform_reported 是资料所列的域名及平台或采集器名称。additional_reference 可能引用相同上游，不能直接算独立验证。部分记录为全球、集团或校园招聘页。网页直接访问受限，HTTP 503 或连接失败不能证明停止招聘。

历史记录的 ats_host_observed 可能含资源或其他地区服务。ats_links_observed 和 ats_http 顺序对应。未观察到 ATS 不能证明没有 ATS。directory_lead_unverified 和历史 recheck.csv 中的 navigation_links_unverified 只作线索。

## 来源和许可

来源链接逐条列于 sources.csv。主要依据包括 [Job-board](https://github.com/jologuevarra555-hue/Job-board/blob/HEAD/sources.json)、[Pathfinder](https://github.com/PDixant/Pathfinder/blob/HEAD/companies.csv)、[Campus Employers](https://github.com/RuiquanQiao/campus-employers/tree/HEAD/data/ca) 和公开职位记录。

部分入口摘自 Santiago Fernández de Valderrama 的 [Career Ops Employer Registry](https://github.com/career-ops-hq/career-ops/tree/HEAD/employers)，依据 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用。已筛选、转换字段、按本库 ID 关联并补入其他来源，原作者未对本库作背书。

在仓库根目录运行 python3 audit/verify.py 可离线核对 1549 个 ID、映射、例外清单及本轮来源一致性。该检查不测试网页连通性。
