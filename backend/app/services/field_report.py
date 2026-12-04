"""田野报告 -- 考古发掘报告编写与审核。关联遗址，汇总日志和发掘成果。"""
from __future__ import annotations
from typing import Any
from app.services.base import BaseModuleService
from app.services.source_citation import source_citation_service
from app.store import store


class FieldReportService(BaseModuleService):
    MODULE = "field_report"
    ENTITY = "报告档案"
    LIST_FIELDS = ["报告编号", "所属遗址", "报告章节", "编写人", "校核人", "审定人", "报告状态", "备注说明"]
    REQUIRED_FIELDS = ["报告编号", "所属遗址", "报告章节"]
    STATUS_ORDER = ["编写中", "待校核", "待审定", "已发布"]
    ACTION_RULES = {"提交校核": "待校核", "审定通过": "待审定", "批准发布": "已发布"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "所属遗址"
    LINK_TARGET = "site_register"
    LINK_TARGET_FIELD = "遗址编号"
    CROSS_CHECK = [
        {"actions": ["批准发布"], "module": "site_register",
         "link_field": "所属遗址", "target_field": "遗址编号",
         "require_statuses": ["发掘中", "已回填"], "require_exists": True},
    ]

    def report_aggregation(self, report_id: int) -> dict[str, Any]:
        """报告汇总：聚合遗址下所有发掘资料。

        出处部分统一走 :class:`SourceCitationService` 的核验明细，
        与论文素材共用同一套可核实出处读取；既有汇总字段、顺序与空列表口径不变。
        """
        entry = store.find(self.MODULE, report_id)
        if entry is None:
            return {"ok": False, "message": f"报告 {report_id} 不存在"}
        site_code = entry.get("所属遗址", "")
        trenches = [r for r in store.rows("trench_layout")
                    if str(r.get("所属遗址", "")) == site_code]
        journals_count = sum(1 for r in store.rows("daily_journal")
                             if any(str(r.get("所属探方", "")) == str(t.get("探方编号", "")) for t in trenches))
        artifacts_count = sum(1 for r in store.rows("artifact_register")
                              if any(str(r.get("出土地点", "")) == str(t.get("探方编号", "")) for t in trenches))
        features_count = sum(1 for r in store.rows("feature_record")
                             if any(str(r.get("所属探方", "")) == str(t.get("探方编号", "")) for t in trenches))
        ceramics = [r for r in store.rows("ceramic_typology")
                    if r.get("status") == "已发表"]
        return {
            "ok": True, "report": entry,
            "source_data": {
                "trenches": len(trenches), "journals": journals_count,
                "artifacts": artifacts_count, "features": features_count,
                "ceramic_publications": len(ceramics),
            },
            "ready_for_publication": journals_count > 0 and artifacts_count > 0,
            # 新增：共用的可核实出处核验明细（不改动上方任何既有字段）。
            "source_verification": source_citation_service.verification_details(
                site_code=str(site_code),
                report_code=str(entry.get("报告编号", "")),
            ),
        }
