# 职位获取复核

[逐家复核表](recheck_jobs.csv) 覆盖全部 1,549 个 ID。[人工筛查线索](navigation_followup.csv) 另列 5 家。下面的登记统计及 http.csv 是复核前的基线。

|原分组|这次访问结果|历史详情链接涉及的 ID|
|---|---|---:|
|495 个曾返回 200 的 ID|495 个返回 503|21|
|406 个此前异常的 ID|398 个返回 503，8 个连接失败|21|
|648 个未登记的 ID|共尝试 1,565 个不同候选网址，均未取得可核验页面|不适用|

已登记的 901 个 ID 对应 626 个不同网址。复测还覆盖 744 个不同的延伸链接或查询地址，其中包括 9 个 Greenhouse 或 Ashby 查询地址。另向 62 个 Workday 地址提交只读职位查询。34 个不同的历史详情候选链接本次均返回 503。请求集中失败，样本响应提示上游连接异常，无法推断各站实际服务状态。未改动 mappings.csv。

original_group 表示原分组人数。000 表示未获得 HTTP 响应。other_checks 中的候选域名可能来自名称推测，不能据此认定为官网。历史链接可能属于集团、其他地区或过期职位。jobs_confirmed 为 unknown 表示无法实时判断，不能视为零职位。


[全表](all.csv) 覆盖 1,549 个唯一 employer_id。[映射](../mappings.csv) 有 901 个 ID，共用 626 个网址。648 个 ID 尚无可登记的路径，其中 94 个有网站，554 个尚未确认适用入口。筛查路径数不能用来推算在招企业数。

[原来缺少映射的 859 家](review859.csv) 中，58 家已访问品牌招聘或招募页，150 家有公开目录或关联品牌线索，4 家只确认招聘导航，647 家仍缺路径。另从原 690 条中撤下 1 条失效记录。五条返回 404 或 410 的旧网址见[撤下记录](retired.csv)，其中 Canada Trust 改用 TD 集团职位板。历史 batch 和 recheck 文件仅供追溯。

## 如何筛查

- 查找 employer_id，对照 [HTTP 复测](http.csv) 和[公开来源](sources.csv)。[例外清单](exceptions.csv) 包括下表最后六类及其他本次未返回 200 的记录，去重后共 1,420 家。未列入例外也不能证明正在招聘。
- 本次按网址去重请求，按 ID 计有 495 条返回 200，380 条返回 503，其余 26 条为拒绝访问、连接失败或其他响应。503 集中出现，可能与访问环境有关。200 可能只是网页框架、跳转或验证页。
- http.csv 中 ats_candidates 是页面链接或资源中发现的候选地址。unchecked 表示未另行请求。请核对雇主、加拿大地点和职位详情。没有观察到 ATS 不能证明没有 ATS。新登记路径全部采用 manual，未启用新的自动适配器。
- review859.csv 的 candidate_sites 包括按名称推测的域名，可能属于同名机构。job_bank_query 和 web_query 是人工检索快捷链接，未逐条核实其搜索结果。它们均不作为招聘入口。review 和全表的 review_zh 说明证据或缺口。

|状态|ID 数|证据范围|
|---|---:|---|
|manual|262|曾访问招聘或招募内容，部分仅为顾问加盟|
|group|83|共用 evidence 所指 ID 的招聘板|
|legacy_http|49|原自动入口曾返回 200|
|legacy_manual|51|原人工入口曾可访问|
|indexed|395|目录、关联品牌或集团路径，须核实法人及适用地区|
|manual_nav|35|站点有招聘导航或说明，目标页待核实|
|legacy_home|19|旧记录仅确认过网站可访问|
|legacy_failed|7|原入口复核失败|
|home_only|94|已有网站，招聘路径待确认|
|unresolved|554|无法确认入口或原入口失效|

状态反映登记时的证据，最新访问结果以 http.csv 为准。verified_endpoint 为历史字段名。
## 来源和许可

来源链接逐条列于 sources.csv。主要依据包括 [Job-board](https://github.com/jologuevarra555-hue/Job-board/blob/HEAD/sources.json)、[Pathfinder](https://github.com/PDixant/Pathfinder/blob/HEAD/companies.csv)、[Campus Employers](https://github.com/RuiquanQiao/campus-employers/tree/HEAD/data/ca) 和公开职位记录。

部分入口摘自 Santiago Fernández de Valderrama 的 [Career Ops Employer Registry](https://github.com/career-ops-hq/career-ops/tree/HEAD/employers)，依据 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用。已筛选、转换字段、按本库 ID 关联并补入其他来源，原作者未对本库作背书。

在仓库根目录运行 python3 audit/verify.py 可离线核对 1549 个 ID、映射、例外清单及本轮来源一致性。该检查不测试网页连通性。
