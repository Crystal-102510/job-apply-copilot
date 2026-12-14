const view = document.querySelector('#view');
const sheet = document.querySelector('#sheet');
const body = document.querySelector('#sheet-body');
const notice = document.querySelector('#notice');
const stages = { sending: '投递中', waiting: '待回复', talking: '沟通中', interview: '面试中', closed: '已结束' };
const resultLabels = { dry_run: '预演完成', sent: '已投递', verified_sent: '已核实投递', failed: '投递失败', skipped_duplicate: '已投递，跳过' };
const state = {
  page: 'applications', filter: 'all', jobFilter: 'all', order: 'score', search: '', jobs: [], records: [],
  selected: new Set(), settings: null, editing: false, needsMatch: false,
  drafts: new Map(), review: [], connected: false, busy: false, task: '', batch: null
};

const esc = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
const key = job => String(job.job_id || job.job_key);
const findJob = id => state.jobs.find(job => key(job) === id);
const day = value => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—';
const step = (label, action, id = '', primary = false, disabled = false) =>
  `<button type="button" class="btn ${primary ? 'primary' : ''}" data-action="${action}" data-id="${esc(id)}" ${disabled ? 'disabled' : ''}>${label}</button>`;
const tag = (value, text = stages[value]) => `<span class="tag ${value}">${esc(text)}</span>`;
const heading = (title, button = '') => `<div class="hero"><h1>${title}</h1>${button}</div>`;
const filters = (values, action, current) => `<div class="filters">${values.map(([id, name]) =>
  `<button type="button" data-action="${action}" data-id="${id}" aria-pressed="${id === current}">${name}</button>`).join('')}</div>`;
const search = () => `<input id="search" type="search" class="search" aria-label="搜索公司或岗位" placeholder="搜索公司或岗位" value="${esc(state.search)}">`;
const table = (headers, rows, empty) => rows.length ? `<div class="table-wrap"><table>
  <thead><tr>${headers.map(label => `<th scope="col">${label}</th>`).join('')}</tr></thead>
  <tbody>${rows.join('')}</tbody></table></div>` : `<div class="empty">${empty}</div>`;
const companyLink = (company, role, action, id) =>
  `<button type="button" class="company" data-action="${action}" data-id="${esc(id)}">${esc(company || '未知公司')}<small>${esc(role || '未知岗位')}</small></button>`;
const matches = (company, role) => `${company || ''} ${role || ''}`.toLowerCase().includes(state.search.trim().toLowerCase());
const show = (title, html) => {
  document.querySelector('#sheet-title').textContent = title;
  body.innerHTML = html;
  if (!sheet.open) sheet.showModal();
};
const message = text => { notice.textContent = text; notice.hidden = !text; };
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function api(path, data) {
  const response = await fetch('/api/' + path, data === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.message || result.error || '请求失败，请重试');
  return result;
}

async function refreshJobs() { state.jobs = (await api('jobs')).jobs; }
async function refreshRecords() { state.records = (await api('applications')).items; }
async function refreshProfile() { state.settings = (await api('settings')).settings; }

function visibleRecords() {
  const sent = new Set(state.records.map(record => record.id));
  const pending = state.batch?.running && !state.batch.dryRun
    ? state.batch.items.filter(item => !sent.has(item.id) && !state.batch.results.some(result => result.job_id === item.id))
      .map(item => ({ ...item, stage: 'sending', events: [] })) : [];
  return [...pending, ...state.records].sort((a, b) =>
    (b.events.at(-1)?.time || b.sent_at || '~').localeCompare(a.events.at(-1)?.time || a.sent_at || '~'));
}

function appointment(record) {
  return record.events.filter(entry => entry.kind === 'interview').at(-1);
}

function recordsTable() {
  const rows = visibleRecords().filter(record =>
    (state.filter === 'all' || state.filter === record.stage) && matches(record.company, record.role));
  return table(['公司 / 岗位', '投递时间', '当前阶段', '最新进展', '下一步'], rows.map(record => {
    const latest = record.events.at(-1)?.text || (record.stage === 'sending' ? '正在投递' : '暂无回复');
    const next = { sending: '等待投递完成', waiting: '等待回复', talking: '回复 HR', closed: '无需跟进',
      interview: appointment(record)?.interview_at ? day(appointment(record).interview_at) + ' 面试' : '确认面试时间' };
    return `<tr><td>${companyLink(record.company, record.role, 'record', record.id)}</td>
      <td>${day(record.sent_at)}</td><td>${tag(record.stage)}</td><td>${esc(latest)}</td><td>${next[record.stage]}</td></tr>`;
  }), state.records.length ? step('清除筛选', 'reset') : step('前往 JD 库', 'jobs'));
}

function progress() {
  if (!state.batch) return '';
  const { running, dryRun, items, results } = state.batch;
  const title = running ? (dryRun ? '预演中' : '投递中') : (dryRun ? '预演结束' : '投递结束');
  return `<div class="delivery-progress"><p role="status"><strong>${title}</strong> · 已处理 ${results.length} / ${items.length} 个岗位</p>
    <progress aria-label="投递进度" max="${items.length}" value="${results.length}"></progress>
    ${state.batch.error ? `<p>${esc(state.batch.error)}</p>` : ''}
    ${state.batch.running ? step('停止任务', 'stop') : step('查看结果', 'result')}</div>`;
}

function applicationsPage() {
  const records = visibleRecords();
  const next = records.find(record => record.stage === 'interview' && appointment(record) &&
    (!appointment(record).interview_at || (Date.parse(appointment(record).interview_at) >= Date.now() &&
      Date.parse(appointment(record).interview_at) <= Date.now() + 7 * 86400000)));
  const tile = (style, name, count) => `<div class="card tile ${style}"><span>${name}</span><strong>${count}</strong></div>`;
  return heading('投递情况') + `<section class="overview" aria-label="投递概览">
    ${next ? `<div class="card tile blue"><span>近期面试</span><div class="appointment">${esc(next.company || next.role || '面试安排')}</div>
      ${step(appointment(next).interview_at ? day(appointment(next).interview_at) + ' ↗' : '确认面试时间 ↗', 'record', next.id)}</div>`
    : tile('blue', '面试中', records.filter(record => record.stage === 'interview').length)}
    ${tile('lime', '待回复', records.filter(record => record.stage === 'waiting').length)}
    ${tile('light', '投递总数', state.records.length)}</section>${progress()}
    <section class="card list"><div class="list-head">${filters([['all', '全部'], ...Object.entries(stages)].map(([id, label]) =>
      [id, label + ' ' + records.filter(record => id === 'all' || record.stage === id).length]), 'stage', state.filter)}${search()}</div>
    <div id="rows">${recordsTable()}</div></section>`;
}

function alreadySent(job) {
  return job.contact_status === 'sent' || state.records.some(record => [key(job), job.canon_id].includes(record.id));
}

function jobsTable() {
  const jobs = state.jobs.filter(job => matches(job.company, job.title) &&
    (state.jobFilter === 'all' || alreadySent(job) === (state.jobFilter === 'sent')));
  if (state.order === 'recent') jobs.sort((a, b) =>
    String(b.last_seen || b.first_seen || '').localeCompare(String(a.last_seen || a.first_seen || '')));
  return table(['选择', '公司 / 岗位', '地点', '匹配结果', '投递状态'], jobs.map(job => {
    const id = key(job);
    const screen = job.screening || {};
    const sent = alreadySent(job);
    return `<tr><td><input type="checkbox" data-job="${esc(id)}" aria-label="选择 ${esc(job.title)}" ${state.selected.has(id) ? 'checked' : ''}
       ${sent || !['apply', 'caution'].includes(screen.decision) || state.busy ? 'disabled' : ''}></td>
      <td>${companyLink(job.company, job.title, 'job', id)}</td><td>${esc(job.extracted?.location || '—')}</td>
      <td>${tag(screen.match_level === 'high' ? 'interview' : 'talking', state.needsMatch ? '待更新' : screen.match_score == null ? '未评估' : screen.match_score + ' 分')}
        <small>${esc(screen.matched_evidence?.[0] || screen.reasons?.[0])}</small></td>
      <td>${sent ? '已投递' : job.contact_status === 'contacted' ? '已有沟通' : '未投递'}</td></tr>`;
  }), state.jobs.length ? step('清除筛选', 'reset') : '还没有岗位，点击「获取 JD」开始。');
}

function selectionBar() {
  return state.selected.size ? `<div class="selection card"><strong>已选 ${state.selected.size} 个岗位</strong>
    <div class="actions">${step('清空选择', 'clear', '', false, state.busy)}${step('准备投递', 'prepare', '', true, state.busy)}</div></div>` : '';
}

function jobsPage() {
  return heading('JD 库', step('获取 JD', 'scan', '', true, state.busy)) + `${state.task === 'scan' ? step('停止获取', 'stop') : ''}
    <section class="card list"><div class="list-head">
    ${filters([['all', '全部'], ['unsent', '未投递'], ['sent', '已投递']], 'job-filter', state.jobFilter)}
    <div class="job-tools"><select id="order" aria-label="岗位排序">
    <option value="score">按匹配分</option><option value="recent" ${state.order === 'recent' ? 'selected' : ''}>按获取时间</option></select>${search()}</div>
    </div><div id="rows">${jobsTable()}</div></section><div id="selection">${selectionBar()}</div>`;
}

function profilePage() {
  if (!state.settings) return heading('个人资料') + '<p>正在读取本地资料…</p>';
  const { profile, materials } = state.settings;
  const field = (name, label, value, multiline = false) => `<label class="field"><strong>${label}</strong>${state.editing
    ? multiline ? `<textarea name="${name}">${esc(value)}</textarea>` : `<input name="${name}" value="${esc(value)}">`
    : `<span class="muted">${esc(value || '未填写')}</span>`}</label>`;
  const target = state.settings.targets.find(item => item.id === state.settings.active_target_id);
  return heading('个人资料', state.editing ? '' : step('编辑资料', 'edit-profile', '', true, state.busy)) + `
    <form id="profile-form"><div class="profile-grid">
    <section class="card"><h2>个人信息与求职意向</h2>${field('identity', '个人介绍', profile.identity)}
      ${field('availability', '到岗与实习安排', profile.availability)}${field('target', '目标岗位', target?.name)}
      ${field('cities', '意向城市', target?.location.allowed.join('、'))}</section>
    <section class="card"><h2>技能与经历</h2>${field('evidence', '能力与项目证据', profile.evidence, true)}</section>
    <section class="card profile-materials"><h2>投递材料</h2>
      ${field('resume', '简历图片路径', materials.resume_image_path)}${field('portfolio', '作品集链接', materials.portfolio_url)}
      ${state.editing ? `<label><input type="checkbox" name="sendImage" ${materials.send_resume_image ? 'checked' : ''}> 发送简历图片</label>
        <label><input type="checkbox" name="sendPortfolio" ${materials.send_portfolio ? 'checked' : ''}> 发送作品集链接</label>` : ''}
    </section></div><div class="actions" style="margin-top:14px">${state.editing
      ? '<button class="btn primary" type="submit">保存</button>' + step('取消', 'cancel-profile')
      : state.needsMatch && state.jobs.length ? step('重新匹配', 'rematch', '', false, state.busy) : ''}</div></form>`;
}

function render() {
  document.querySelectorAll('[data-page]').forEach(tab => {
    if (tab.dataset.page === state.page) tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  });
  view.innerHTML = ({ applications: applicationsPage, jobs: jobsPage, profile: profilePage })[state.page]();
}

function go(page) {
  state.page = page;
  state.search = '';
  state.editing = false;
  sheet.close();
  render();
}

function showJob(id) {
  const job = findJob(id);
  if (!job) return;
  const screening = job.screening || {};
  show(job.title || '岗位详情', `<p>${esc(job.company)} · ${esc(job.extracted?.location)}</p>
    <article class="card"><h3>完整 JD</h3><p style="white-space:pre-wrap">${esc(job.raw_text || '暂无完整 JD')}</p></article>
    <article class="card"><h3>匹配结果</h3><p>匹配点：${esc(screening.matched_evidence?.join('；') || '暂无')}</p>
      <p>待补充：${esc(screening.capability_gaps?.join('；') || '暂无')}</p></article>`);
}

function showRecord(id) {
  const record = visibleRecords().find(item => item.id === id);
  if (!record) return;
  const job = findJob(id);
  const interview = appointment(record);
  show(record.company || record.role || '投递详情', `<div class="actions">${tag(record.stage)} ${job ? step('查看 JD', 'job', id) : ''}</div>
    ${interview ? `<article class="card"><h3>面试安排</h3><p>${interview.interview_at ? day(interview.interview_at) : '待确认时间'}</p><p>${esc(interview.text)}</p></article>` : ''}
    ${record.stage !== 'closed' && record.stage !== 'sending' ? `<div class="actions">${step('记录 HR 反馈', 'feedback', id)}
      ${step(interview ? '更新面试安排' : '记录面邀', 'interview', id)}${step('结束跟进', 'finish', id)}</div>` : ''}
    <h3>投递时间线</h3><ol class="timeline">
      ${record.events.slice().reverse().map(entry => `<li><small>${day(entry.time)}</small><p>${esc(entry.text)}</p></li>`).join('')}
      <li><strong>${record.sent_at ? '投递成功' : '开始投递'}</strong><small>${day(record.sent_at)}</small></li>
    </ol>`);
}

function followupForm(id, stage) {
  const titles = { talking: '记录 HR 反馈', interview: '记录面试安排', closed: '结束跟进' };
  show(titles[stage], `<form id="followup" class="fields" data-id="${esc(id)}" data-stage="${stage}">
    ${stage === 'interview' ? '<label class="field">面试时间<input name="time" type="datetime-local"></label>' : ''}
    <label class="field">${stage === 'closed' ? '结束原因' : '内容'}<textarea name="text" required></textarea></label>
    <div class="actions"><button class="btn primary">保存</button>${step('取消', 'record', id)}</div></form>`);
}

async function scan() {
  if (state.busy) return;
  const before = new Set(state.jobs.map(key));
  state.busy = true;
  state.task = 'scan';
  render();
  try {
    message('正在获取 JD…');
    await api('scan', {});
    let status;
    do {
      await delay(700);
      status = await api('status');
      await refreshJobs();
      message('正在获取 JD · 已新增 ' + state.jobs.filter(job => !before.has(key(job))).length + ' 个岗位');
      if (state.page === 'jobs') view.querySelector('#rows').innerHTML = jobsTable();
    } while (status.scan_running);
    if (status.last_error) throw new Error(status.last_error);
    const count = state.jobs.filter(job => !before.has(key(job))).length;
    message(count ? `已新增 ${count} 个岗位` : '暂无新增岗位');
  } finally {
    state.busy = false;
    state.task = '';
    if (!state.editing) render();
  }
}

async function prepare() {
  if (state.busy || !state.selected.size) return;
  await runTask(async () => {
    state.connected = false;
    const selection = await api('selection', { job_keys: [...state.selected] });
    if (selection.count !== state.selected.size) throw new Error('部分岗位已不可投递，请刷新岗位列表后重选');
    const { items } = await api('greetings/generate', {});
    state.review = items.map(item => ({ ...item, greeting: state.drafts.get(item.job_id) ?? item.greeting }));
    const materials = await api('materials');
    const settings = state.settings?.materials || {};
    const delivery = [settings.send_resume_image ? settings.resume_image_path || '简历图片未设置' : '',
      materials.portfolio_message].filter(Boolean).join(' · ');
    show('确认投递内容', `${state.review.map((item, index) => `<label class="field"><strong>${esc(item.company)} · ${esc(item.title)}</strong>
      <textarea data-draft="${index}">${esc(item.greeting)}</textarea></label>`).join('')}
      <p>${esc(delivery || '发送已确认的话术')}</p>
      <p id="connection" role="status"></p><div class="actions">${step('测试连通性', 'check')}${step(materials.dry_run ? '开始预演' : '确认投递', 'send', '', true, true)}</div>`);
  });
}

async function check() {
  const result = body.querySelector('#connection');
  const send = body.querySelector('[data-action="send"]');
  const test = body.querySelector('[data-action="check"]');
  state.connected = false;
  send.disabled = test.disabled = true;
  result.textContent = '正在测试连通性…';
  try {
    await api('connection', {});
    if (!sheet.open || !result.isConnected) return;
    state.connected = true;
    send.disabled = false;
    result.textContent = '连接正常';
  } catch (error) {
    result.textContent = error.message;
  } finally {
    test.disabled = false;
  }
}

function showResult() {
  show('投递进度', `<div id="batch-result">${batchResult()}</div>${step('查看投递进展', 'applications', '', true)}`);
}

function batchResult() {
  return progress() + state.batch.items.map(item => {
    const result = state.batch.results.find(entry => entry.job_id === item.id);
    return `<div class="materials"><span>${esc(item.company)} · ${esc(item.role)}
      ${result?.error ? `<small>${esc(result.error)}</small>` : ''}</span>
      ${tag(result ? 'closed' : state.batch.running ? 'sending' : 'closed',
        result ? resultLabels[result.status] || '已跳过' : state.batch.running ? (state.batch.dryRun ? '预演中' : '投递中') : '未处理')}</div>`;
  }).join('');
}

async function send() {
  if (!state.connected || state.busy) return;
  state.connected = false;
  body.querySelector('[data-action="send"]').disabled = true;
  await runTask(async () => {
    const status = await api('status');
    await api('greetings/update', { items: state.review.map(({ job_id, greeting }) => ({ job_id, greeting })) });
    await api('greetings/approve', {});
    await api('apply', {});
    state.batch = { running: true, dryRun: status.dry_run, results: [], error: '',
      items: state.review.map(item => ({ id: item.job_id, company: item.company, role: item.title })) };
    state.selected.clear();
    render();
    showResult();
    try {
      do {
        await delay(550);
        const latest = await api('status');
        state.batch.results = latest.run_log;
        state.batch.running = latest.running;
        state.batch.error = latest.last_error;
        await refreshRecords();
        if (!state.editing) render();
        const result = body.querySelector('#batch-result');
        if (result) result.innerHTML = batchResult();
      } while (state.batch.running);
      await refreshJobs();
    } finally {
      state.batch.running = false;
    }
  });
}

async function saveProfile(form) {
  const data = new FormData(form);
  const old = state.settings;
  const value = name => String(data.get(name) || '').trim();
  const profile = { identity: value('identity'), availability: value('availability'), evidence: value('evidence') };
  const allowed = value('cities').split(/[、,，\n]/).map(city => city.trim()).filter(Boolean);
  const oldTarget = old.targets.find(target => target.id === old.active_target_id);
  const targets = old.targets.map(target => target === oldTarget ? {
    ...target, name: value('target') || target.name, location: {
      ...target.location, enabled: Boolean(allowed.length || target.location.excluded.length || target.location.allow_remote), allowed
    }
  } : target);
  const materials = { ...old.materials, resume_image_path: value('resume'), portfolio_url: value('portfolio'),
    send_resume_image: data.has('sendImage'), send_portfolio: data.has('sendPortfolio') };
  const { settings } = await api('settings', { ...old, profile, materials, targets });
  state.settings = settings;
  state.needsMatch ||= old.profile.evidence !== settings.profile.evidence ||
    JSON.stringify(old.targets) !== JSON.stringify(settings.targets);
  state.editing = false;
  message('资料已保存');
  render();
}

async function runTask(task) {
  if (state.busy) return;
  state.busy = true;
  try { await task(); }
  finally { state.busy = false; if (!state.editing) render(); }
}

const actions = {
  close: () => sheet.close(),
  applications: () => go('applications'),
  jobs: () => go('jobs'),
  reset: () => { state.filter = state.jobFilter = 'all'; state.search = ''; render(); },
  stage: id => { state.filter = id; render(); },
  'job-filter': id => { state.jobFilter = id; render(); },
  clear: () => { state.selected.clear(); render(); },
  job: showJob, record: showRecord,
  feedback: id => followupForm(id, 'talking'),
  interview: id => followupForm(id, 'interview'),
  finish: id => followupForm(id, 'closed'),
  scan, prepare, check, send, result: showResult,
  stop: async () => { await api('stop', {}); message('正在停止任务…'); },
  'edit-profile': () => { state.editing = true; render(); },
  'cancel-profile': () => { state.editing = false; render(); },
  rematch: () => runTask(async () => {
    const { count } = await api('rematch', {});
    await refreshJobs();
    state.needsMatch = false;
    message(`已重新匹配 ${count} 个岗位`);
  })
};

function reportError(error) {
  const text = error.message || '操作失败，请重试';
  if (sheet.open) {
    let alert = body.querySelector('[role="alert"]');
    if (!alert) {
      alert = document.createElement('p');
      alert.setAttribute('role', 'alert');
      body.prepend(alert);
    }
    alert.textContent = text;
  } else message(text);
}

document.addEventListener('click', event => {
  const tab = event.target.closest('[data-page]');
  if (tab) { go(tab.dataset.page); return; }
  const control = event.target.closest('[data-action]');
  if (control) Promise.resolve().then(() => actions[control.dataset.action]?.(control.dataset.id)).catch(reportError);
});
document.addEventListener('input', event => {
  const { target } = event;
  if (target.id === 'search') {
    state.search = target.value;
    view.querySelector('#rows').innerHTML = state.page === 'jobs' ? jobsTable() : recordsTable();
  } else if (target.dataset.draft !== undefined) {
    const item = state.review[Number(target.dataset.draft)];
    item.greeting = target.value;
    state.drafts.set(item.job_id, item.greeting);
  }
});
document.addEventListener('change', event => {
  const { target } = event;
  if (target.dataset.job) {
    if (target.checked) state.selected.add(target.dataset.job);
    else state.selected.delete(target.dataset.job);
    view.querySelector('#selection').innerHTML = selectionBar();
  } else if (target.id === 'order') {
    state.order = target.value;
    view.querySelector('#rows').innerHTML = jobsTable();
  }
});
document.addEventListener('submit', event => {
  event.preventDefault();
  const form = event.target;
  if (form.id === 'profile-form') saveProfile(form).catch(reportError);
  if (form.id === 'followup') void (async () => {
    const values = new FormData(form);
    const time = values.get('time');
    await api('applications', { job_id: form.dataset.id, stage: form.dataset.stage, text: values.get('text'),
      interview_at: time ? new Date(time).toISOString() : '' });
    await refreshRecords();
    render();
    showRecord(form.dataset.id);
  })().catch(reportError);
});

render();
Promise.all([refreshJobs(), refreshRecords(), refreshProfile()]).then(render).catch(reportError);
