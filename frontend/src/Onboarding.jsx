import React, { useState } from "react";
import { api } from "./api.js";
import { Sparkles, School, GraduationCap, MapPin, Target, NotebookPen, Rocket, Loader2 } from "lucide-react";

const SCHOOL_SUGGESTIONS = [
  "北京大学", "清华大学", "中国人民大学", "北京师范大学", "北京航空航天大学",
  "复旦大学", "上海交通大学", "同济大学", "华东师范大学", "南京大学", "东南大学",
  "浙江大学", "中国科学技术大学", "合肥工业大学", "武汉大学", "华中科技大学",
  "中山大学", "华南理工大学", "深圳大学", "四川大学", "电子科技大学",
  "西安交通大学", "西北工业大学", "哈尔滨工业大学", "吉林大学", "山东大学",
  "中国海洋大学", "厦门大学", "湖南大学", "中南大学", "重庆大学", "天津大学",
  "南开大学", "郑州大学", "兰州大学", "云南大学", "广西大学", "南昌大学",
  "贵州大学", "福州大学", "苏州大学", "暨南大学", "北京理工大学", "中国农业大学",
];

const PROVINCES = [
  "北京市", "天津市", "上海市", "重庆市", "河北省", "山西省", "辽宁省", "吉林省",
  "黑龙江省", "江苏省", "浙江省", "安徽省", "福建省", "江西省", "山东省", "河南省",
  "湖北省", "湖南省", "广东省", "海南省", "四川省", "贵州省", "云南省", "陕西省",
  "甘肃省", "青海省", "内蒙古自治区", "广西壮族自治区", "西藏自治区",
  "宁夏回族自治区", "新疆维吾尔自治区",
];

const DIRECTIONS = [
  "餐饮美食", "电商零售", "教育培训", "文创设计", "软件开发/科技服务",
  "生活服务", "健康养生", "文旅体验", "农业/农产品", "循环经济", "其他",
];

const EMPTY = {
  school: "",
  major: "",
  province: "",
  city: "",
  district: "",
  direction: "",
  background: "",
  strengths: "",
};

function Field({ icon: Icon, label, required, children }) {
  return (
    <label className="field">
      <span className="field-label">
        <Icon size={15} /> {label} {required && <em>*</em>}
      </span>
      {children}
    </label>
  );
}

export default function Onboarding({ existingSid, onDone }) {
  const [form, setForm] = useState(EMPTY);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    for (const k of ["school", "major", "province", "city", "district", "direction", "background"]) {
      if (!form[k].trim()) {
        setError("请完整填写所有字段（所在地请精确到区/镇）");
        return;
      }
    }
    setSubmitting(true);
    try {
      let sid = existingSid;
      if (!sid) {
        const created = await api.createSession();
        sid = created.sid;
      }
      await api.saveProfile(sid, form);
      onDone(sid);
    } catch (err) {
      setError(`提交失败：${err.message}`);
      setSubmitting(false);
    }
  };

  return (
    <div className="onboarding">
      <div className="ob-card">
        <header className="ob-head">
          <div className="ob-logo">
            <Sparkles size={26} />
          </div>
          <h1>创建你的创业项目</h1>
          <p>填写基本信息，生成项目分析并进入工作区。</p>
        </header>

        <form onSubmit={submit} className="ob-form">
          <div className="ob-grid">
            <Field icon={School} label="学校" required>
              <input list="school-list" value={form.school} onChange={set("school")} placeholder="例如：浙江大学" />
              <datalist id="school-list">
                {SCHOOL_SUGGESTIONS.map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
            </Field>
            <Field icon={GraduationCap} label="所学专业" required>
              <input value={form.major} onChange={set("major")} placeholder="例如：计算机科学与技术" />
            </Field>

            <Field icon={MapPin} label="所在地 · 省份" required>
              <input list="province-list" value={form.province} onChange={set("province")} placeholder="例如：浙江省" />
              <datalist id="province-list">
                {PROVINCES.map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
            </Field>
            <Field icon={MapPin} label="所在地 · 城市" required>
              <input value={form.city} onChange={set("city")} placeholder="例如：杭州市" />
            </Field>
            <Field icon={MapPin} label="所在地 · 区/镇" required>
              <input value={form.district} onChange={set("district")} placeholder="例如：西湖区转塘街道" />
            </Field>

            <Field icon={Target} label="创业方向" required>
              <input list="direction-list" value={form.direction} onChange={set("direction")} placeholder="例如：校园咖啡外卖" />
              <datalist id="direction-list">
                {DIRECTIONS.map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
            </Field>
          </div>

          <Field icon={Sparkles} label="个人特长（选填）">
            <textarea rows={3} maxLength={2000} value={form.strengths} onChange={set("strengths")}
              placeholder="例如：擅长摄影和视频剪辑，有社团运营经验；会 Python，每周能投入 10 小时。可说明熟练程度和实际经历。" />
            <span className="cs-hint">用于分析适合承担的任务、团队分工和落地路径，保存后可随时修改。</span>
          </Field>

          <Field icon={NotebookPen} label="创业方向背景信息" required>
            <textarea
              rows={4}
              value={form.background}
              onChange={set("background")}
              placeholder="介绍一下你的想法：想解决什么问题、目标人群是谁、目前有哪些资源/团队、遇到的困难…"
            />
          </Field>

          {error && <div className="ob-error">⚠ {error}</div>}

          <button className="ob-submit" type="submit" disabled={submitting}>
            {submitting ? (
              <>
                <Loader2 size={18} className="spin" /> 正在提交并分析…
              </>
            ) : (
              <>
                <Rocket size={18} /> 开始分析，进入工作区
              </>
            )}
          </button>
        </form>

        <footer className="ob-foot">
          提交后系统将自动分析：学校画像 · 所在地人口比例 · 需求关系 · 落地建议
        </footer>
      </div>
    </div>
  );
}
