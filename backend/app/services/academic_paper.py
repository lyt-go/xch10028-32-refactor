"""学术论文 -- 基于发掘资料的研究论文管理。关联遗址、报告和陶器类型学。"""
from __future__ import annotations
from typing import Any
from app.services.base import BaseModuleService
from app.services.source_citation import source_citation_service
from app.store import store


class AcademicPaperService(BaseModuleService):
    MODULE = "academic_paper"
    ENTITY = "论文档案"
    LIST_FIELDS = ["论文标题", "研究遗址", "作者团队", "发表期刊", "发表年份", "关键词", "登记人", "备注说明"]
    REQUIRED_FIELDS = ["论文标题", "研究遗址", "作者团队"]
    STATUS_ORDER = ["待登记", "已登记", "已发表", "已引用"]
    ACTION_RULES = {"确认登记": "已登记", "标记发表": "已发表", "记录引用": "已引用"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "研究遗址"
    LINK_TARGET = "site_register"
    LINK_TARGET_FIELD = "遗址编号"
    CROSS_CHECK = [
        {"actions": ["确认登记"], "module": "site_register",
         "link_field": "研究遗址", "target_field": "遗址编号",
         "require_statuses": ["发掘中", "已回填"], "require_exists": True},
    ]

    def paper_research_materials(self, paper_id: int) -> dict[str, Any]:
        """论文研究素材：关联报告、陶器类型、团队。

        出处部分与报告汇总共用 :class:`SourceCitationService` 的核验明细；
        既有素材字段、顺序与空列表口径不变。
        """
        entry = store.find(self.MODULE, paper_id)
        if entry is None:
            return {"ok": False, "message": f"论文 {paper_id} 不存在"}
        site_code = entry.get("研究遗址", "")
        reports = [r for r in store.rows("field_report")
                   if str(r.get("所属遗址", "")) == site_code]
        ceramics = [r for r in store.rows("ceramic_typology")
                    if r.get("status") == "已发表"]
        teams = [r for r in store.rows("cooperation_team")
                 if r.get("status") == "参与中"]
        return {
            "ok": True, "paper": entry,
            "source_reports": [{"id": r["id"], "chapter": r.get("报告章节"), "status": r.get("status")} for r in reports],
            "ceramic_refs": [{"id": c["id"], "type": c.get("器型类型"), "period": c.get("分期断代")} for c in ceramics],
            "collaborating_teams": [{"id": t["id"], "name": t.get("团队名称"), "role": t.get("分工内容")} for t in teams],
            "publication_ready": len(reports) > 0,
            # 新增：共用的可核实出处核验明细（只含本论文实际引用的报告与论文专属出处）。
            "source_verification": source_citation_service.paper_verification_details(
                site_code=str(site_code),
                paper_code=str(entry.get("论文编号") or entry.get("论文标题", "")),
            ),
        }

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """标记发表须以出处核验明细成套核对：正文独立出处齐备即可接续发正文，
        图证未核只挂附图工作；无出处登记的记录维持原有通用流转。"""
        entry = store.find(self.MODULE, entry_id)
        if action == "标记发表" and entry is not None:
            paper_code = str(entry.get("论文编号") or entry.get("论文标题", ""))
            site_code = str(entry.get("研究遗址", ""))
            details = source_citation_service.paper_verification_details(
                site_code=site_code, paper_code=paper_code
            )
            has_citations = bool(details["body_sources"] or details["figure_sources"])
            review = source_citation_service.publication_review(paper_code=paper_code)
            if has_citations and not review.get("can_publish_body"):
                return None, (
                    "标记发表被驳回：正文出处未全部核验通过。"
                    f"核对结论：{review.get('decision')}"
                )
            result_entry, message = super()._run_action(entry_id, action)
            if result_entry is not None and has_citations:
                message = (
                    f"{message}；{review['decision']}。"
                    f"可发正文受理号：{review.get('body_acceptance_ids')}；"
                    f"待核附图：{len(review.get('pending_figures', []))} 张"
                )
                result_entry["publication_review"] = review
            return result_entry, message
        return super()._run_action(entry_id, action)
