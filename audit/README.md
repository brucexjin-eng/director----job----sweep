# 招聘入口核验

最新快照见 [全部 1549 家](all.csv)、[本轮补查的 1157 家](recheck.csv) 和 [例外清单](exceptions.csv)。按 employer_id 连接。batch1 至 batch5 为初次审计的历史记录。

本轮以 mappings.csv 的 4a5927102d741cc5f8639d4e2df955de0129b6a5 版本为起点，保留原 392 条。新增 12 条人工招聘页、9 条共享入口和 31 条官网导航路径。目前 444 个 ID 有映射，涉及 295 个不同网址。部分页面仅提供顾问招募，需确认雇佣关系。另有 1105 个 ID 无映射。

|状态|ID 数|核验范围|
|---|---:|---|
|manual|204|从官网或品牌站跟进到招聘内容，人工核对职位、地区和雇佣法人|
|group|83|共用 evidence 所指 ID 的招聘板，不能证明该法人当前有岗位|
|legacy_http|49|原非人工入口曾返回 HTTP 200，未验证完整职位列表|
|legacy_manual|51|原人工入口曾可访问，需人工查岗|
|manual_nav|31|官网快照存在招聘导航或应聘说明，按 review_zh 定位，职位页未验证|
|legacy_home|19|原映射仅确认过站点可访问|
|legacy_failed|7|原入口复核失败，保留原始映射|
|home_only|107|已有网站，未核实适用的招聘链接|
|unresolved|998|未确认可用入口，见逐家原因|

例外清单含最后五类，共 1162 个 ID。人工和共享入口不能计入自动扫描成功率。

## 证据与限制

本轮每个待补 ID 选取一个既有站点、名录线索或候选域名重试，共 1106 个去重网址。按 ID 计，retry_candidate_http 中 778 条为 503，378 条为 000（连接或传输失败），1 条为 403。该列描述候选请求，未必对应最终采用的链接。集中失败可能来自网络环境，不能说明企业官网停运。补充记录来自先前读取的网页快照、官网链接或关联公司披露，未确认实时可用性。未得到独立分支 GitHub Actions 的运行结果。

website 为采用的站点。directory_lead_unverified 仅为名录线索。navigation_links_unverified 是旧网页出现的待查链接。ats_host_observed 可能含资源、其他地区或第三方服务。ats_links_observed 与 ats_http 按顺序对应。未观察到 ATS 不代表没有 ATS。新增人工路径不启用自动适配器。

从仓库根目录运行 python3 audit/verify.py 可核对主表、映射、例外清单和共享关系。主表 employers_public_v4.csv 未改动。
