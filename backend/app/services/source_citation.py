"""出处核验明细 -- 报告汇总与论文素材共用的出处读取与核验。

两处业务（田野报告 ``report_aggregation``、学术论文 ``paper_research_materials``）
原先各自拼装一遍出处；本模块提供唯一、可核实的出处核验明细：

- 正文实地记录：凭独立公开许可/作者许可受理后即核验通过，可独立支撑发稿；
- 附图出处：受理后处于待核，报告补报的附图勘误与其成套核对，补核完成前不给出
  更正后的可用来源，也不允许只改说明而继续沿用错误来源；
- 修订按实际引用定位（报告编号 + 所属遗址 + 报告章节），邻址同名章节不受影响。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.store import store

# 引用类型
CITATION_BODY = "正文"
CITATION_FIGURE = "附图"

# 许可类型
LICENSE_PUBLIC = "独立公开许可"
LICENSE_AUTHOR = "作者许可"
LICENSE_NONE = "未声明"
GRANTED_LICENSES = (LICENSE_PUBLIC, LICENSE_AUTHOR)

# 核验/勘误状态
STATUS_VERIFIED = "核验通过"        # 出处核验通过，可用于发表
STATUS_PENDING = "待核"             # 图证等待补核
CORRIGENDUM_PENDING = "待核"        # 勘误已受理，随图证一并补核
CORRIGENDUM_VALID = "有效"          # 图证补核完成，勘误生效
CORRIGENDUM_VOID = "失效"

# 出处来源模块 -> 业务编号字段（无编号字段的模块按记录 id 定位）
SOURCE_CODE_FIELD = {
    "drawing_archive": "绘图编号",
    "artifact_register": "遗物编号",
    "feature_record": "遗迹编号",
    "survey_mapping": "测绘对象",
}
FIGURE_MODULES = ("photography_log", "drawing_archive")


class SourceCitationService:
    """出处受理、附图勘误与发表成套核对的共享服务。"""

    # ------------------------------------------------------------------
    # 基础读取
    # ------------------------------------------------------------------

    @staticmethod
    def _find_report(report_code: str) -> dict[str, Any] | None:
        return next(
            (r for r in store.rows("field_report")
             if str(r.get("报告编号", "")) == str(report_code)),
            None,
        )

    @staticmethod
    def _find_paper(paper_code: str) -> dict[str, Any] | None:
        return next(
            (r for r in store.rows("academic_paper")
             if str(r.get("论文编号", "")) == str(paper_code)
             or str(r.get("论文标题", "")) == str(paper_code)),
            None,
        )

    @staticmethod
    def _find_source(source_module: str, source_id: int) -> dict[str, Any] | None:
        if source_module not in store.module_names():
            return None
        return next(
            (r for r in store.rows(source_module) if r.get("id") == source_id),
            None,
        )

    @staticmethod
    def _source_label(source_module: str, source: dict[str, Any] | None) -> str:
        if source is None:
            return ""
        code_field = SOURCE_CODE_FIELD.get(source_module)
        if code_field and source.get(code_field):
            return str(source[code_field])
        return f"{source_module}#{source.get('id')}"

    def _scope_citations(
        self,
        *,
        site_code: str | None = None,
        report_code: str | None = None,
        paper_code: str | None = None,
    ) -> list[dict[str, Any]]:
        """按实际引用范围取出处，各条件取交集。

        报告编号唯一定位实际引用，同名章节不会串址；论文编号精确匹配，
        只返回明确登记给该论文的出处，同遗址其他报告的出处不会泄漏进来。
        """
        rows = store.citation_rows()
        if report_code is not None:
            rows = [r for r in rows if str(r.get("报告编号", "")) == str(report_code)]
        if paper_code is not None:
            rows = [r for r in rows if str(r.get("论文编号", "")) == str(paper_code)]
        if site_code is not None:
            rows = [r for r in rows if str(r.get("所属遗址", "")) == str(site_code)]
        return sorted(rows, key=lambda r: r["id"])

    def _corrigenda_for(self, citation_id: int) -> list[dict[str, Any]]:
        rows = [
            r for r in store.corrigendum_rows()
            if r.get("出处受理号") == citation_id
        ]
        return sorted(rows, key=lambda r: r["id"])

    # ------------------------------------------------------------------
    # 共用核验明细（报告汇总 / 论文素材唯一出处读取入口）
    # ------------------------------------------------------------------

    def _build_details(
        self, citations: list[dict[str, Any]], scope: dict[str, str]
    ) -> dict[str, Any]:
        """把一组已按实际引用范围收敛的出处组装成可核实核验明细。

        空列表与字段顺序在此固定，报告汇总与论文素材共用同一份组装逻辑。
        """
        body_sources: list[dict[str, Any]] = []
        figure_sources: list[dict[str, Any]] = []
        for citation in citations:
            source = self._find_source(
                citation["来源模块"], int(citation["来源记录id"])
            )
            corrigenda = self._corrigenda_for(int(citation["id"]))
            active_corrigendum = next(
                (c for c in reversed(corrigenda)
                 if c.get("勘误状态") != CORRIGENDUM_VOID),
                None,
            )
            detail = {
                "citation_id": citation["id"],          # 出处受理号
                "acceptance_code": citation.get("受理号", ""),
                "citation_type": citation.get("引用类型", ""),
                "site_code": citation.get("所属遗址", ""),
                "report_code": citation.get("报告编号", ""),
                "chapter": citation.get("报告章节", ""),
                "paper_code": citation.get("论文编号", ""),
                "source_module": citation.get("来源模块", ""),
                "source_id": citation.get("来源记录id"),
                "source_code": self._source_label(
                    citation.get("来源模块", ""), source
                ),
                "source_exists": source is not None,
                "license": citation.get("许可类型", LICENSE_NONE),
                "verification_status": citation.get("核验状态", STATUS_PENDING),
                "verified": citation.get("核验状态") == STATUS_VERIFIED,
                # 图证：当前有效勘误及其更正来源；未补核前 corrected_source 为空，
                # 调用方不得回退到错误来源。
                "corrigendum_id": active_corrigendum["id"]
                if active_corrigendum else None,
                "corrigendum_status": active_corrigendum.get("勘误状态")
                if active_corrigendum else None,
                "corrected_source": active_corrigendum.get("更正后来源")
                if active_corrigendum
                and active_corrigendum.get("勘误状态") == CORRIGENDUM_VALID
                else None,
                "follow_up_owner": active_corrigendum.get("补核方")
                if active_corrigendum else None,
            }
            if detail["citation_type"] == CITATION_FIGURE:
                figure_sources.append(detail)
            else:
                body_sources.append(detail)

        return {
            "scope": scope,
            "body_sources": body_sources,
            "figure_sources": figure_sources,
            "corrigenda": [
                c
                for citation in citations
                for c in self._corrigenda_for(int(citation["id"]))
            ],
            "body_ready": bool(body_sources) and all(
                item["verified"] for item in body_sources
            ),
            "figures_pending": [
                item for item in figure_sources if not item["verified"]
            ],
            "checked_at": date.today().isoformat(),
        }

    def verification_details(
        self,
        *,
        site_code: str | None = None,
        report_code: str | None = None,
        paper_code: str | None = None,
        chapter: str | None = None,
    ) -> dict[str, Any]:
        """返回可核实的出处核验明细。空列表与输出顺序口径固定。"""
        citations = self._scope_citations(
            site_code=site_code, report_code=report_code, paper_code=paper_code
        )
        if chapter is not None:
            citations = [
                r for r in citations if str(r.get("报告章节", "")) == str(chapter)
            ]
        return self._build_details(
            citations,
            {
                "site_code": site_code or "",
                "report_code": report_code or "",
                "paper_code": paper_code or "",
                "chapter": chapter or "",
            },
        )

    def paper_verification_details(
        self, *, site_code: str, paper_code: str
    ) -> dict[str, Any]:
        """论文素材视角：只取明确登记给该论文的出处，与报告侧共用同一组装逻辑。"""
        return self.verification_details(site_code=site_code, paper_code=paper_code)

    # ------------------------------------------------------------------
    # 出处受理（登记核验明细）
    # ------------------------------------------------------------------

    def register_citation(self, payload: dict[str, Any]) -> dict[str, Any]:
        """登记一条现场引用出处并受理，返回受理号与核验结论。"""
        report_code = str(payload.get("报告编号", "")).strip()
        source_module = str(payload.get("来源模块", "")).strip()
        citation_type = str(payload.get("引用类型", "")).strip()
        try:
            source_id = int(payload.get("来源记录id"))
        except (TypeError, ValueError):
            return {"ok": False, "message": "来源记录id缺失或非法，无法受理出处"}

        report = self._find_report(report_code)
        if report is None:
            return {"ok": False, "message": f"报告 {report_code} 不存在，无法受理出处"}
        source = self._find_source(source_module, source_id)
        if source is None:
            return {
                "ok": False,
                "message": f"来源 {source_module}/{source_id} 不存在，无法受理出处",
            }
        if citation_type not in (CITATION_BODY, CITATION_FIGURE):
            return {"ok": False, "message": "引用类型必须为「正文」或「附图」"}

        license_type = str(payload.get("许可类型", "")).strip() or LICENSE_NONE
        chapter = str(payload.get("报告章节") or report.get("报告章节", "")).strip()
        # 实际引用定位：遗址 + 报告编号 + 章节三重范围，杜绝同名章节串址。
        site_code = str(report.get("所属遗址", ""))
        if citation_type == CITATION_FIGURE and source_module not in FIGURE_MODULES:
            return {
                "ok": False,
                "message": f"附图出处只能引用摄影/绘图档案，收到的是 {source_module}",
            }

        # 同一实际引用范围的同一来源不重复受理。
        duplicate = next(
            (
                r for r in self._scope_citations(
                    site_code=site_code, report_code=report_code
                )
                if r.get("来源模块") == source_module
                and r.get("来源记录id") == source_id
                and r.get("引用类型") == citation_type
                and str(r.get("报告章节", "")) == chapter
            ),
            None,
        )
        if duplicate is not None:
            return {
                "ok": True,
                "message": "该出处已受理，沿用既有受理号",
                "citation": duplicate,
            }

        if citation_type == CITATION_BODY:
            # 正文：有独立证据（来源存在）且许可齐备，受理即核验通过。
            verification_status = (
                STATUS_VERIFIED if license_type in GRANTED_LICENSES else STATUS_PENDING
            )
        else:
            # 附图：受理后图证仍待核，等待报告补报勘误与补核。
            verification_status = STATUS_PENDING

        stored = store.insert_citation(
            {
                "受理号": f"SRC-{date.today().isoformat()}-{source_module}-{source_id}",
                "引用类型": citation_type,
                "所属遗址": site_code,
                "报告编号": report_code,
                "报告章节": chapter,
                "论文编号": str(payload.get("论文编号", "")).strip(),
                "来源模块": source_module,
                "来源记录id": source_id,
                "来源编号": self._source_label(source_module, source),
                "许可类型": license_type,
                "核验状态": verification_status,
                "登记人": str(payload.get("登记人", "")).strip(),
                "备注": str(payload.get("备注", "")).strip(),
            }
        )
        return {
            "ok": True,
            "message": (
                f"出处已受理（受理号 {stored['id']}），核验状态：{verification_status}"
            ),
            "citation": stored,
        }

    # ------------------------------------------------------------------
    # 附图勘误（须先拿到报告正文受理号）
    # ------------------------------------------------------------------

    def submit_corrigendum(self, payload: dict[str, Any]) -> dict[str, Any]:
        """报告补报附图出处勘误。前提：同一报告正文出处已经受理。"""
        report_code = str(payload.get("报告编号", "")).strip()
        try:
            citation_id = int(payload.get("出处受理号"))
        except (TypeError, ValueError):
            return {"ok": False, "message": "出处受理号缺失或非法，无法补报勘误"}

        report = self._find_report(report_code)
        if report is None:
            return {"ok": False, "message": f"报告 {report_code} 不存在，无法补报勘误"}
        citation = next(
            (r for r in store.citation_rows() if r.get("id") == citation_id), None
        )
        if citation is None:
            return {"ok": False, "message": f"出处受理号 {citation_id} 不存在"}
        # 只能修订自己的实际引用，邻址同名章节的出处不在范围内。
        if str(citation.get("报告编号", "")) != report_code:
            return {
                "ok": False,
                "message": "勘误报告编号与出处实际引用不一致，拒绝跨报告修订",
            }
        if citation.get("引用类型") != CITATION_FIGURE:
            return {"ok": False, "message": "附图勘误只能针对附图出处"}

        body_citations = [
            r for r in self._scope_citations(report_code=report_code)
            if r.get("引用类型") == CITATION_BODY
        ]
        accepted_body = [r for r in body_citations if r.get("核验状态")]
        if not accepted_body:
            return {
                "ok": False,
                "message": "报告正文尚无已受理出处，须先取得正文受理号再送附图勘误",
            }

        wrong_source = str(payload.get("错误来源", "")).strip()
        corrected_source = str(payload.get("更正后来源", "")).strip()
        if not wrong_source or not corrected_source:
            return {
                "ok": False,
                "message": "勘误须列明错误来源与更正后来源，不能只更新说明",
            }

        stored = store.insert_corrigendum(
            {
                "出处受理号": citation_id,
                "报告编号": report_code,
                "所属遗址": citation.get("所属遗址", ""),
                "报告章节": citation.get("报告章节", ""),
                "附图编号": citation.get("来源编号", ""),
                "错误来源": wrong_source,
                "更正后来源": corrected_source,
                "勘误状态": CORRIGENDUM_PENDING,
                "补核方": str(payload.get("补核方", "")).strip(),
                "提交人": str(payload.get("提交人", "")).strip(),
                "正文受理号": [r["id"] for r in accepted_body],
            }
        )
        return {
            "ok": True,
            "message": (
                f"附图勘误已受理（勘误号 {stored['id']}），图证待补核；"
                "原作者可凭正文受理号继续完成正文发表"
            ),
            "corrigendum": stored,
            "body_acceptance_ids": [r["id"] for r in accepted_body],
        }

    def complete_corrigendum(self, corrigendum_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        """补核完成：勘误生效，对应附图出处核验通过。"""
        corrigendum = next(
            (r for r in store.corrigendum_rows() if r.get("id") == corrigendum_id),
            None,
        )
        if corrigendum is None:
            return {"ok": False, "message": f"勘误 {corrigendum_id} 不存在"}
        verified_source = str(payload.get("更正后来源", "")).strip()
        if not verified_source:
            return {"ok": False, "message": "补核须确认更正后来源，无法闭环"}

        updated = store.update_corrigendum(
            corrigendum_id,
            {"勘误状态": CORRIGENDUM_VALID, "更正后来源": verified_source,
             "补核结论": str(payload.get("补核结论", "")).strip()},
        )
        citation_id = corrigendum["出处受理号"]
        if next((r for r in store.citation_rows() if r.get("id") == citation_id), None) is not None:
            store.update_citation(citation_id, {"核验状态": STATUS_VERIFIED})
        return {
            "ok": True,
            "message": f"勘误 {corrigendum_id} 已生效，附图出处 {citation_id} 核验通过",
            "corrigendum": updated,
        }

    # ------------------------------------------------------------------
    # 标记发表成套核对（给原作者与编辑的回执）
    # ------------------------------------------------------------------

    def publication_review(
        self,
        *,
        report_code: str | None = None,
        paper_code: str | None = None,
    ) -> dict[str, Any]:
        """按出处核验明细 + 有效勘误成套核对，给出能否接续发表的回执。"""
        if report_code is None and paper_code is None:
            return {"ok": False, "message": "须指定报告编号或论文编号"}

        site_code = ""
        details: dict[str, Any]
        if paper_code is not None:
            paper = self._find_paper(paper_code)
            if paper is None:
                return {"ok": False, "message": f"论文 {paper_code} 不存在"}
            site_code = str(paper.get("研究遗址", ""))
            # 论文视角：只看明确登记给该论文的出处，同址其他报告不串入。
            details = self.verification_details(
                site_code=site_code, paper_code=paper_code
            )
        else:
            report = self._find_report(report_code)
            if report is None:
                return {"ok": False, "message": f"报告 {report_code} 不存在"}
            site_code = str(report.get("所属遗址", ""))
            details = self.verification_details(
                site_code=site_code, report_code=report_code
            )

        body_sources = details["body_sources"]
        figure_sources = details["figure_sources"]
        corrigenda = details["corrigenda"]
        pending_figures = [s for s in figure_sources if not s["verified"]]
        verified_figures = [s for s in figure_sources if s["verified"]]

        body_ready = bool(body_sources) and all(s["verified"] for s in body_sources)
        full_ready = body_ready and not pending_figures and (
            not figure_sources or all(s["verified"] for s in figure_sources)
        )

        # 老议程：不考虑勘误时的核对结果（沿用错误来源 / 图证缺失）。
        legacy_agenda = {
            "errata_applied": False,
            "body_ready": body_ready,
            "figure_sources_blocked": len(figure_sources),
            "note": "无勘误老议程下附图沿用原始出处，图证未核部分不得发稿",
        }

        # 邻址同名章节：确认修订只影响实际引用。
        chapter_names = sorted({s["chapter"] for s in body_sources + figure_sources if s["chapter"]})
        same_name_checks = []
        for chapter in chapter_names:
            other_reports = [
                {"report_code": r.get("报告编号"), "site_code": r.get("所属遗址"),
                 "chapter": r.get("报告章节")}
                for r in store.rows("field_report")
                if str(r.get("报告章节", "")) == chapter
                and str(r.get("所属遗址", "")) != site_code
            ]
            affected = any(
                str(c.get("报告章节", "")) == chapter
                and str(c.get("所属遗址", "")) != site_code
                for c in corrigenda
            )
            same_name_checks.append(
                {"chapter": chapter, "other_site_reports": other_reports,
                 "revision_leaked": affected}
            )

        if full_ready:
            decision = "全文可发表"
        elif body_ready:
            decision = "正文可接续发表，附图待补核"
        else:
            decision = "暂缓发表：正文出处未全部核验通过"

        return {
            "ok": True,
            "decision": decision,
            "can_publish_body": body_ready,
            "can_publish_full": full_ready,
            "scope": {"site_code": site_code, "report_code": report_code or "",
                      "paper_code": paper_code or ""},
            "body_acceptance_ids": sorted({s["citation_id"] for s in body_sources}),
            "publishable_body_sources": [
                {
                    "citation_id": s["citation_id"],
                    "acceptance_code": s["acceptance_code"],
                    "report_code": s["report_code"],
                    "chapter": s["chapter"],
                    "source_module": s["source_module"],
                    "source_code": s["source_code"],
                    "license": s["license"],
                }
                for s in body_sources if s["verified"]
            ],
            "verified_figures": verified_figures,
            "pending_figures": [
                {
                    "citation_id": s["citation_id"],
                    "report_code": s["report_code"],
                    "chapter": s["chapter"],
                    "source_code": s["source_code"],
                    "corrigendum_id": s["corrigendum_id"],
                    "corrigendum_status": s["corrigendum_status"],
                    "follow_up_owner": s["follow_up_owner"],
                }
                for s in pending_figures
            ],
            "corrigenda": corrigenda,
            "legacy_agenda": legacy_agenda,
            "same_name_chapter_checks": same_name_checks,
            "checked_at": date.today().isoformat(),
        }


source_citation_service = SourceCitationService()
