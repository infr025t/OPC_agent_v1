import React, { useEffect, useState } from 'react';
import {
  ArrowRight, BriefcaseBusiness, CircleDollarSign, Code2, Headphones,
  LayoutGrid, ListChecks, Megaphone, MessageSquareText, RefreshCw,
} from 'lucide-react';
import { api } from './api.js';

const SERVICES = [
  { title: '创业规划', icon: ListChecks, description: '结合项目背景和个人特长，整理市场定位、阶段计划与关键节点。', cost: '支持离线规则。启用模型后，分析和部分规划会调用 API。', action: '打开助理 Agent', target: 'assistant' },
  { title: '营销内容', icon: Megaphone, description: '生成推广文案与素材说明，在营销工作区查看、修改和验收。', cost: '启用模型后，成批生成文案和素材可能包含多次调用。', action: '打开营销工作区', target: 'sale' },
  { title: '开发与文件', icon: Code2, description: '生成网页原型，或为选中的本地文件夹提出新增和修改方案。', cost: '手动新建文件在本地完成。生成 AI 文件方案需要配置模型。', action: '打开开发工作区', target: 'code' },
  { title: '微信接待', icon: Headphones, description: '在已校准的 Windows 微信私聊中读取文字，按规则或配置生成回复。', cost: '本地识别和关键词回复不调用模型。启用 AI 回复后，未命中规则的消息可能调用 API。', action: '打开客服 Agent', target: 'customer' },
  { title: 'AI 文字聊天', icon: MessageSquareText, description: '围绕当前项目实时讨论问题，支持停止生成和查看历史。', cost: '发送消息会调用已配置的模型。输入包含相关项目资料和对话历史。', action: '打开 AI 聊天', target: 'chat' },
  { title: '经营记录', icon: BriefcaseBusiness, description: '维护产品或服务报价、咨询、订单意向、任务验收和收支。', cost: '日常登记在本地完成。AI 拆解目标需要配置模型。', action: '打开产品与价格', target: 'business', section: 'products' },
];

export function ServiceMenu({ onNavigate, onOpenAssistant }) {
  return (
    <section className="service-page" aria-labelledby="service-title">
      <header className="service-page-head">
        <div>
          <h2 id="service-title"><LayoutGrid size={20} />服务菜单</h2>
          <p>查看每项服务的用途、交付内容和模型调用条件。</p>
        </div>
        <button className="chip-btn" onClick={() => onNavigate('costs')}>查看成本说明<ArrowRight size={14} /></button>
      </header>
      <div className="service-grid">
        {SERVICES.map(({ title, icon: Icon, description, cost, action, target, section }) => (
          <article className="service-card" key={target}>
            <h3><Icon size={18} />{title}</h3>
            <p>{description}</p>
            <p className="service-note">{cost}</p>
            <button className="chip-btn" onClick={target === 'assistant' ? onOpenAssistant : () => onNavigate(target, section)}>
              {action}<ArrowRight size={14} />
            </button>
          </article>
        ))}
      </div>
    </section>
  );
}

const number = new Intl.NumberFormat('zh-CN');
const format = value => number.format(value);

function DailyUsage({ data }) {
  const { usage, limits, model, ai_available: available } = data;
  const budgetReached = usage.calls >= limits.daily_calls || usage.total_tokens >= limits.daily_tokens;
  return (
    <section className="cost-section" aria-labelledby="daily-cost-title">
      <h3 id="daily-cost-title">本项目今日用量</h3>
      <p className="service-note">{usage.date} · 按后台所在电脑的日期统计 · {available ? `当前模型 ${model}` : '当前未配置模型密钥'}</p>
      <dl className="cost-metrics">
        <div><dt>模型请求 / 调用上限</dt><dd>{format(usage.calls)} / {format(limits.daily_calls)}</dd></div>
        <div><dt>已报告 Token / 用量上限</dt><dd>{format(usage.total_tokens)} / {format(limits.daily_tokens)}</dd></div>
        <div><dt>报告用量的请求</dt><dd>{format(usage.reported_calls)} 次</dd></div>
      </dl>
      <p className="service-note">
        已报告输入 {format(usage.input_tokens)} Token，输出 {format(usage.output_tokens)} Token。
        {usage.pending_calls > 0 && ` ${format(usage.pending_calls)} 次请求尚无结果。`}
        {usage.unreported_calls > 0 && ` ${format(usage.unreported_calls)} 次请求未取得用量，实际账单可能包含这些费用。`}
      </p>
      {budgetReached && <p className="business-warning">本项目已达到今日调用或用量上限。</p>}
    </section>
  );
}

export function CostPanel({ sid, onNavigate }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    api.business(sid, '/costs').then(
      result => { if (active) setData(result); },
      err => { if (active) setError(err.message); },
    ).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [sid, refresh]);

  return (
    <section className="service-page" aria-labelledby="cost-title">
      <header className="service-page-head">
        <div>
          <h2 id="cost-title"><CircleDollarSign size={20} />成本说明</h2>
          <p>核对当前项目的模型用量，并了解各项费用在哪里产生和记录。</p>
        </div>
        <button className="chip-btn" disabled={loading} onClick={() => setRefresh(value => value + 1)}>
          <RefreshCw size={14} />{loading ? '正在读取用量' : '刷新用量'}
        </button>
      </header>
      {error && <p role="alert" className="folder-error">读取用量失败。{error}{data ? ' 下方保留上次读取的数据。' : ''}</p>}
      {data && <DailyUsage data={data} />}
      <div className="cost-grid">
        <section className="cost-section">
          <h3>模型 API</h3>
          <p>使用自己配置的密钥。服务商按模型的输入、输出及适用的缓存等计费规则结算，实际扣费请查看对应账号的账单。一次 Agent 任务可能发起多次请求。</p>
          <p>预算限制本项目新增的 AI 请求。已经发出的请求仍可能产生费用，Token 上限按服务商已返回的用量判断。</p>
          <button className="chip-btn" onClick={() => onNavigate('business', 'settings')}>调整 AI 调用预算<ArrowRight size={14} /></button>
        </section>
        <section className="cost-section">
          <h3>本地操作与经营支出</h3>
          <p>浏览本地文件、登记收支、查看任务记录、微信本地识别和关键词回复在电脑上完成。打开服务菜单和本页也无需调用模型。</p>
          <p>材料、投放、配送和已核实的 API 账单可登记到收支记录。项目报表以登记金额为准。</p>
          <button className="chip-btn" onClick={() => onNavigate('business', 'ledger')}>打开收支记录<ArrowRight size={14} /></button>
        </section>
      </div>
    </section>
  );
}
