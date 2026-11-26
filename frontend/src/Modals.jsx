import React, { useState } from "react";
import { api } from "./api.js";
import { Md, AgeBars, Tip } from "./ui.jsx";
import { X, Loader2, Sparkles, School, MapPin, Target, Lightbulb, Save } from "lucide-react";

// ---------------- 分析报告弹窗 ----------------
export function AnalysisModal({ analysis, analyzing, onClose }) {
  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal analysis-modal" onClick={(e) => e.stopPropagation()}>
        <header className="modal-head">
          <span className="modal-title">
            <Sparkles size={17} /> 背景分析报告
          </span>
          <div className="modal-head-right">
            {analysis && analysis.generated_by && (
              <span className="gen-badge">✨ {analysis.generated_by}</span>
            )}
            <Tip label="关闭" side="bottom">
              <button className="icon-btn" onClick={onClose} aria-label="关闭">
                <X size={18} />
              </button>
            </Tip>
          </div>
        </header>

        <div className="modal-body">
          {analyzing && !analysis && (
            <div className="modal-loading">
              <Loader2 size={22} className="spin" /> 系统正在分析你的背景信息…
            </div>
          )}

          {!analysis && !analyzing && (
            <div className="modal-loading">暂无分析结果，请先在「背景信息」中完成录入。</div>
          )}

          {analysis && (
            <>
              {analysis.ai_insight && (
                <section className="an-block ai-block">
                  <h3>🤖 AI 深度洞察</h3>
                  <Md text={analysis.ai_insight} />
                </section>
              )}

              <section className="an-summary">
                <div className="an-score">
                  <div className="score-ring" style={{ "--p": analysis.demand.fit_score }}>
                    <span>{analysis.demand.fit_score}</span>
                  </div>
                  <div className="score-label">本地需求匹配度</div>
                </div>
                <p className="an-summary-text">{analysis.summary}</p>
              </section>

              <section className="an-block">
                <h3><School size={15} /> 学校画像</h3>
                <div className="kv-grid">
                  <div className="kv"><span>学校</span><b>{analysis.school.name}</b></div>
                  <div className="kv"><span>层次</span><b>{analysis.school.level}</b></div>
                  <div className="kv"><span>类型</span><b>{analysis.school.kind}</b></div>
                  <div className="kv"><span>在校生</span><b>约 {analysis.school.students} 万人</b></div>
                  <div className="kv"><span>优势学科</span><b>{analysis.school.strength}</b></div>
                  <div className="kv"><span>你的专业</span><b>{analysis.school.major}</b></div>
                </div>
                <p className="an-para">{analysis.school.atmosphere}</p>
                <div className="tag-row">
                  {analysis.school.tags.map((t) => (
                    <span className="tag" key={t}>{t}</span>
                  ))}
                </div>
                <Md text={analysis.school.resources.map((r) => `- ${r}`).join("\n")} />
              </section>

              <section className="an-block">
                <h3><MapPin size={15} /> 所在地画像 · 人口比例</h3>
                <div className="kv-grid">
                  <div className="kv"><span>行政区划</span><b>{analysis.location.province} · {analysis.location.city} · {analysis.location.district}</b></div>
                  <div className="kv"><span>常住人口</span><b>约 {analysis.location.pop} 万</b></div>
                  <div className="kv"><span>城镇化率</span><b>{analysis.location.urban_rate}%</b></div>
                  <div className="kv"><span>在校大学生</span><b>约 {analysis.location.students} 万</b></div>
                  <div className="kv"><span>大学生占比</span><b>{analysis.location.student_ratio}%</b></div>
                  <div className="kv"><span>人均可支配收入</span><b>{analysis.location.income} 万元/年</b></div>
                </div>
                <h4 className="an-sub">人口年龄结构</h4>
                <AgeBars age={analysis.location.age} />
                <div className="kv-grid">
                  <div className="kv"><span>支柱产业</span><b>{analysis.location.industries}</b></div>
                  <div className="kv"><span>消费特征</span><b>{analysis.location.consumption}</b></div>
                </div>
                <p className="an-note">📌 {analysis.location.note}</p>
              </section>

              <section className="an-block">
                <h3><Target size={15} /> 需求关系分析</h3>
                <p className="an-para">
                  创业方向：<b>{analysis.demand.direction}</b>（{analysis.demand.category}）· 目标人群：{analysis.demand.groups}
                </p>
                <h4 className="an-sub">匹配依据</h4>
                <Md text={analysis.demand.fit_reasons.map((r) => `- ${r}`).join("\n")} />
                <h4 className="an-sub">机会点</h4>
                <Md text={analysis.demand.opportunities.map((r) => `- ${r}`).join("\n")} />
                <h4 className="an-sub">风险提示</h4>
                <Md text={analysis.demand.risks.map((r) => `- ${r}`).join("\n")} />
              </section>

              <section className="an-block">
                <h3><Lightbulb size={15} /> 落地建议</h3>
                <Md text={analysis.suggestions.map((r) => `1. ${r}`).join("\n")} />
              </section>

              {analysis.personal?.strengths && <section className="an-block">
                <h3><Sparkles size={15} /> 个人特长与分工建议</h3>
                <p className="an-para" style={{whiteSpace:'pre-wrap'}}>{analysis.personal.strengths}</p>
                <Md text={analysis.personal.suggestions.map((r) => `- ${r}`).join("\n")} />
              </section>}

              <p className="an-disclaimer">⚠ {analysis.disclaimer}</p>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

// ---------------- 背景信息编辑弹窗 ----------------
const FIELDS = [
  ["school", "学校"],
  ["major", "所学专业"],
  ["province", "省份"],
  ["city", "城市"],
  ["district", "区/镇"],
  ["direction", "创业方向"],
];

export function ProfileModal({ profile, onClose, onSaved }) {
  const [form, setForm] = useState({ ...(profile || {}) });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const save = async () => {
    for (const k of ["school", "major", "province", "city", "district", "direction", "background"]) {
      if (!(form[k] || "").trim()) {
        setError("请完整填写所有字段");
        return;
      }
    }
    setSaving(true);
    setError("");
    try {
      await onSaved(form);
      onClose();
    } catch (e) {
      setError(`保存失败：${e.message}`);
      setSaving(false);
    }
  };

  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal profile-modal" onClick={(e) => e.stopPropagation()}>
        <header className="modal-head">
          <span className="modal-title">✏️ 背景信息（编辑后自动重新分析）</span>
          <Tip label="关闭" side="bottom">
            <button className="icon-btn" onClick={onClose} aria-label="关闭">
              <X size={18} />
            </button>
          </Tip>
        </header>
        <div className="modal-body">
          <div className="ob-grid">
            {FIELDS.map(([k, label]) => (
              <label className="field" key={k}>
                <span className="field-label">{label} <em>*</em></span>
                <input value={form[k] || ""} onChange={set(k)} />
              </label>
            ))}
          </div>
          <label className="field">
            <span className="field-label">个人特长（选填）</span>
            <textarea rows={3} maxLength={2000} value={form.strengths || ""} onChange={set("strengths")}
              placeholder="填写擅长的技能、熟练程度和实际经历，例如摄影、编程、销售或社团运营。" />
            <span className="cs-hint">保存后重新分析，并用于后续 Agent 的任务规划和建议。</span>
          </label>
          <label className="field">
            <span className="field-label">创业背景信息 <em>*</em></span>
            <textarea rows={4} value={form.background || ""} onChange={set("background")} />
          </label>
          {error && <div className="ob-error">⚠ {error}</div>}
          <button className="ob-submit" onClick={save} disabled={saving}>
            {saving ? <><Loader2 size={16} className="spin" /> 保存并重新分析…</> : <><Save size={16} /> 保存并重新分析</>}
          </button>
        </div>
      </div>
    </div>
  );
}
