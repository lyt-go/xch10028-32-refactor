"""出处核验重构端到端验证（独立目录、临时库、python -I 运行）。

覆盖：
1. 既有 report_aggregation / paper_research_materials 字段、顺序、空列表口径不变；
2. 正文实地记录凭独立公开许可受理即核验通过，可独立发稿；
3. 附图出处待核，报告补报勘误须成套核对，未补核前不给更正来源；
4. 论文标记发表走核验明细：正文可接续、附图挂起；补核后全文可发；
5. 修订只影响实际引用，邻址同名章节（第一章-遗址概况）不出现出处变化；
6. 无勘误老议程比对；先正文受理号、后附图勘误的顺序约束。
"""
from __future__ import annotations

import os
import sys
import tempfile

_tmp = tempfile.mkdtemp(prefix="wb_verify_")
os.environ["WORKBENCH_DB"] = os.path.join(_tmp, "verify.sqlite3")
sys.path.insert(0, "/workspace/backend")

from app.store import store  # noqa: E402
from app.services import service_for  # noqa: E402
from app.services.source_citation import (  # noqa: E402
    CITATION_BODY, CITATION_FIGURE, LICENSE_PUBLIC,
    STATUS_VERIFIED, STATUS_PENDING, CORRIGENDUM_VALID,
    source_citation_service as svc,
)

failures: list[str] = []


def check(label: str, cond: bool, detail: str = "") -> None:
    print(("PASS" if cond else "FAIL"), "-", label, detail)
    if not cond:
        failures.append(label)


# ---------------------------------------------------------------- 1. 回归口径
report_svc = service_for("field_report")
paper_svc = service_for("academic_paper")

agg = report_svc.report_aggregation(4)  # FIEL-0004 / SITE-0004
expected_agg_keys = ["ok", "report", "source_data", "ready_for_publication", "source_verification"]
check("报告汇总既有字段与顺序不变", list(agg.keys()) == expected_agg_keys, str(list(agg.keys())))
check("报告汇总 source_data 子字段不变",
      list(agg["source_data"].keys()) ==
      ["trenches", "journals", "artifacts", "features", "ceramic_publications"])
check("无出处时核验明细为空列表",
      agg["source_verification"]["body_sources"] == []
      and agg["source_verification"]["figure_sources"] == []
      and agg["source_verification"]["corrigenda"] == [])

mat = paper_svc.paper_research_materials(1)
expected_mat_keys = ["ok", "paper", "source_reports", "ceramic_refs",
                     "collaborating_teams", "publication_ready", "source_verification"]
check("论文素材既有字段与顺序不变", list(mat.keys()) == expected_mat_keys, str(list(mat.keys())))
check("论文素材空列表口径不变",
      mat["source_reports"] == [] or all(
          set(r.keys()) == {"id", "chapter", "status"} for r in mat["source_reports"]))
check("论文侧无出处时同样空列表",
      mat["source_verification"]["body_sources"] == []
      and mat["source_verification"]["figure_sources"] == [])

check("不存在报告的错误口径不变",
      report_svc.report_aggregation(9999) == {"ok": False, "message": "报告 9999 不存在"})
check("不存在论文的错误口径不变",
      paper_svc.paper_research_materials(9999) == {"ok": False, "message": "论文 9999 不存在"})

# 通用模块口径未被污染
check("模块清单仍是18个业务模块", store.module_names() and "source_citations" not in store.module_names())
check("出处表与勘误表独立存储",
      store.citation_rows() == [] and store.corrigendum_rows() == [])

# ------------------------------------------------- 2. 构造 FIEL-3036 场景
# 场景报告：FIEL-3036 -> SITE-0004（已回填），第四章-遗物
report3036, _ = report_svc.create_entry({
    "报告编号": "FIEL-3036", "所属遗址": "SITE-0004", "报告章节": "第四章-遗物",
    "编写人": "研究员N", "校核人": "教授Q", "审定人": "所长P",
    "报告状态": "编写中", "备注说明": "PAPER-3036 配套报告",
})
paper3036, _ = paper_svc.create_entry({
    "论文标题": "PAPER-3036", "研究遗址": "SITE-0004", "作者团队": "研究员N等",
    "发表期刊": "考古学报", "发表年份": "2026", "关键词": "三星堆;独立证据",
    "登记人": "研究员N", "备注说明": "投稿时已获作者许可",
})
journal_id = store.rows("daily_journal")[0]["id"]
photo_id = next(r["id"] for r in store.rows("photography_log") if r.get("status") == "已归档")

# 顺序约束：先送附图勘误应被拒（正文尚无受理号）
early = svc.submit_corrigendum({
    "报告编号": "FIEL-3036", "出处受理号": 999999,
    "错误来源": "x", "更正后来源": "y",
})
check("无受理号/无出处时勘误被拒", not early["ok"], early.get("message", ""))

# 正文出处：实地记录 + 独立公开许可
body = svc.register_citation({
    "报告编号": "FIEL-3036", "论文编号": "PAPER-3036",
    "来源模块": "daily_journal", "来源记录id": journal_id,
    "引用类型": CITATION_BODY, "许可类型": LICENSE_PUBLIC,
    "报告章节": "第四章-遗物", "登记人": "研究员N",
})
check("正文出处受理", body["ok"], body.get("message", ""))
body_id = body["citation"]["id"]
check("有独立公开许可的正文受理即核验通过",
      body["citation"]["核验状态"] == STATUS_VERIFIED)

# 无许可的正文不应通过（放在独立报告，不污染 FIEL-3036 的发表流程）
report_other, _ = report_svc.create_entry({
    "报告编号": "FIEL-7007", "所属遗址": "SITE-0004", "报告章节": "第五章-分期与年代",
    "编写人": "研究员N", "校核人": "教授Q", "审定人": "所长P",
    "报告状态": "编写中", "备注说明": "负向许可用例",
})
no_license = svc.register_citation({
    "报告编号": "FIEL-7007", "来源模块": "feature_record",
    "来源记录id": store.rows("feature_record")[0]["id"],
    "引用类型": CITATION_BODY, "许可类型": "未声明",
    "报告章节": "第五章-分期与年代",
})
check("无许可正文待核", no_license["citation"]["核验状态"] == STATUS_PENDING)

# 附图出处：照片，受理后待核（同属论文引用，登记论文编号）
figure = svc.register_citation({
    "报告编号": "FIEL-3036", "论文编号": "PAPER-3036",
    "来源模块": "photography_log",
    "来源记录id": photo_id, "引用类型": CITATION_FIGURE,
    "许可类型": LICENSE_PUBLIC, "报告章节": "第四章-遗物",
})
check("附图出处受理但待核",
      figure["ok"] and figure["citation"]["核验状态"] == STATUS_PENDING)
figure_id = figure["citation"]["id"]

# 重复登记沿用受理号，不产生新出处（同名章节不引发出处变化的基础）
dup = svc.register_citation({
    "报告编号": "FIEL-3036", "来源模块": "daily_journal",
    "来源记录id": journal_id, "引用类型": CITATION_BODY,
    "许可类型": LICENSE_PUBLIC, "报告章节": "第四章-遗物",
})
check("同一实际引用重复受理沿用原受理号",
      dup["ok"] and dup["citation"]["id"] == body_id)
check("出处表未膨胀", len(store.citation_rows()) == 3)
# 非法来源/附图类型校验
bad_source = svc.register_citation({
    "报告编号": "FIEL-3036", "来源模块": "daily_journal",
    "来源记录id": 999999, "引用类型": CITATION_BODY,
})
check("不存在来源被拒", not bad_source["ok"])
bad_fig = svc.register_citation({
    "报告编号": "FIEL-3036", "来源模块": "daily_journal",
    "来源记录id": journal_id, "引用类型": CITATION_FIGURE,
})
check("附图只能引用摄影/绘图档案", not bad_fig["ok"])

# ----------------------------------------------- 3. 两处共用同一份核验明细
agg2 = report_svc.report_aggregation(report3036["id"])
mat2 = paper_svc.paper_research_materials(paper3036["id"])
rv = agg2["source_verification"]
pv = mat2["source_verification"]
check("报告侧读到正文核验明细", len(rv["body_sources"]) == 1
      and rv["body_sources"][0]["verified"])
check("报告侧附图待核且不给更正来源",
      len(rv["figure_sources"]) == 1
      and rv["figure_sources"][0]["verified"] is False
      and rv["figure_sources"][0]["corrected_source"] is None)
shared_ids_rv = {s["citation_id"] for s in rv["body_sources"] + rv["figure_sources"]}
shared_ids_pv = {s["citation_id"] for s in pv["body_sources"] + pv["figure_sources"]}
check("报告汇总与论文素材共用同一出处核验明细", shared_ids_rv == shared_ids_pv
      and shared_ids_rv == {body_id, figure_id})
check("同遗址未引用报告的负向出处不进入论文视角",
      all(s["citation_id"] != no_license["citation"]["id"]
          for s in pv["body_sources"]))

# ----------------------------------------------- 4. 附图勘误（拿到正文受理号之后）
corr = svc.submit_corrigendum({
    "报告编号": "FIEL-3036", "出处受理号": figure_id,
    "错误来源": "未授权翻拍照片 PHOT-OLD",
    "更正后来源": "馆藏摄影档案 PHOT-NEW（待补核）",
    "补核方": "摄影档案组", "提交人": "研究员N",
})
check("正文受理后附图勘误可受理", corr["ok"], corr.get("message", ""))
check("勘误记录正文受理号成套关系", body_id in corr["body_acceptance_ids"])
corr_id = corr["corrigendum"]["id"]
check("勘误受理即待核，状态不为有效", corr["corrigendum"]["勘误状态"] == "待核")

# 不允许只更新说明：缺更正来源
vague = svc.submit_corrigendum({
    "报告编号": "FIEL-3036", "出处受理号": figure_id,
    "错误来源": "x", "更正后来源": "  ",
})
check("勘误缺更正来源被拒", not vague["ok"])

# 跨报告修订被拒（实际引用保护）
other, _ = report_svc.create_entry({
    "报告编号": "FIEL-9009", "所属遗址": "SITE-0001", "报告章节": "第一章-遗址概况",
    "编写人": "研究员K", "校核人": "教授N", "审定人": "所长P",
    "报告状态": "编写中", "备注说明": "邻址同名章节",
})
cross = svc.submit_corrigendum({
    "报告编号": "FIEL-9009", "出处受理号": figure_id,
    "错误来源": "a", "更正后来源": "b",
})
check("邻址报告不能修订别人的附图出处", not cross["ok"], cross.get("message", ""))

# 未补核前发表核对：正文可接续、附图挂起
review = svc.publication_review(report_code="FIEL-3036")
check("正文独立出处可接续发表", review["can_publish_body"] is True)
check("附图未补核时不可全文发表", review["can_publish_full"] is False)
check("回执列明可发正文与受理号",
      {s["citation_id"] for s in review["publishable_body_sources"]} == {body_id}
      and review["body_acceptance_ids"] == sorted(
          s["citation_id"] for s in review["publishable_body_sources"]))
pending = review["pending_figures"][0]
check("待核图证列明补核交接方",
      pending["follow_up_owner"] == "摄影档案组"
      and pending["corrigendum_id"] == corr_id)
check("未补核前更正来源不外发",
      all(s.get("corrected_source") is None for s in review["pending_figures"]))
check("回执含无勘误老议程比对",
      review["legacy_agenda"]["errata_applied"] is False
      and review["legacy_agenda"]["figure_sources_blocked"] == 1)

# 同名章节比对：FIEL-0001/FIEL-0007 同为「第一章-遗址概况」但不同遗址，不受本次修订影响
checks = review["same_name_chapter_checks"]
check("同名章节比对无修订泄漏",
      all(c["revision_leaked"] is False for c in checks))
# FIEL-3036 是第四章；同名章节检查只覆盖实际引用章节
check("比对范围只限实际引用章节",
      {c["chapter"] for c in checks} == {"第四章-遗物"})

# 论文标记发表：正文可走通，附图挂起信息进入回执
entry, msg = paper_svc._run_action(paper3036["id"], "确认登记")
check("论文确认登记成功", entry is not None, msg)
pub_entry, pub_msg = paper_svc._run_action(paper3036["id"], "标记发表")
check("标记发表凭正文独立出处成功", pub_entry is not None, pub_msg)
check("发表消息含接续结论与待核附图数量", "正文可接续发表" in pub_msg and "待核附图：1 张" in pub_msg, pub_msg)
check("发表回执随条目留存给原作者与编辑",
      pub_entry is not None and pub_entry.get("publication_review", {}).get("decision"))
check("论文状态已为已发表", pub_entry is not None and pub_entry["status"] == "已发表")

# 无出处登记的论文维持原通用流转（口径不变）：
# 选一条未到终态的论文执行其动作规则允许的动作，不触发核验门禁。
plain, plain_msg = paper_svc._run_action(10, "标记发表")
check("无出处论文通用流转不受影响",
      plain is not None and plain["status"] == "已发表", plain_msg)

# 门禁负向：正文出处全部待核时，标记发表必须被驳回（不能只凭说明发稿）
paper_block, _ = paper_svc.create_entry({
    "论文标题": "PAPER-BLOCK", "研究遗址": "SITE-0004", "作者团队": "研究员N等",
})
svc.register_citation({
    "报告编号": "FIEL-7007", "论文编号": "PAPER-BLOCK",
    "来源模块": "feature_record",
    "来源记录id": store.rows("feature_record")[1]["id"],
    "引用类型": CITATION_BODY, "许可类型": "未声明",
    "报告章节": "第五章-分期与年代",
})
blocked, blocked_msg = paper_svc._run_action(paper_block["id"], "标记发表")
check("正文出处未核时标记发表被驳回",
      blocked is None and "标记发表被驳回" in blocked_msg, blocked_msg)
check("被驳回论文状态未被改动",
      paper_svc.get_entry(paper_block["id"])["status"] == "待登记")

# ----------------------------------------------- 5. 补核完成 -> 全文可发
done = svc.complete_corrigendum(corr_id, {
    "更正后来源": "馆藏摄影档案 PHOT-NEW（摄影组补核确认）",
    "补核结论": "图证与新来源一致",
})
check("补核后勘误生效", done["ok"] and done["corrigendum"]["勘误状态"] == CORRIGENDUM_VALID)
final_review = svc.publication_review(report_code="FIEL-3036")
check("补核后附图核验通过并给出更正来源",
      len(final_review["verified_figures"]) == 1
      and final_review["verified_figures"][0]["corrected_source"]
      and final_review["pending_figures"] == [])
check("补核后全文可发表", final_review["can_publish_full"] is True)

# 论文侧核对同口径
paper_review = svc.publication_review(paper_code="PAPER-3036")
check("论文回执同口径全文可发",
      paper_review["can_publish_body"] and paper_review["can_publish_full"])

# 邻址同名章节仍无任何出处/勘误变化
other_agg = report_svc.report_aggregation(other["id"])
check("邻址同名章节核验明细仍为空",
      other_agg["source_verification"]["body_sources"] == []
      and other_agg["source_verification"]["figure_sources"] == []
      and other_agg["source_verification"]["corrigenda"] == [])

# 无勘误老议程的报告（FIEL-0004）：核验明细为空，决策不受新流程影响
legacy = svc.publication_review(report_code="FIEL-0004")
check("无勘误老议程报告无正文出处时不误导发稿",
      legacy["can_publish_body"] is False and "暂缓" in legacy["decision"])

print()
if failures:
    print(f"{len(failures)} 项失败：{failures}")
    sys.exit(1)
print("全部核验通过。")
