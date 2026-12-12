'use strict';
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const call = async (n, ...a) => { try { const r = await window.pywebview.api[n](...a); return r === null || r === undefined ? {} : r; } catch (e) { return { error: String(e) }; } };
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const ALL = ['view', 'edit', 'script', 'manage'];
const PERM_L = { view: 'Görüntüle', edit: 'Sahneyi düzenle', script: 'Script yaz', manage: 'Üye yönet' };
const ROLE_L = { owner: 'Sahip', admin: 'Yönetici', editor: 'Editör', viewer: 'İzleyici', custom: 'Özel' };
const PRESET = { admin: ALL, editor: ['view', 'edit', 'script'], viewer: ['view'] };
const TYPES = {
  box: { name: 'Kutu', g: '▭', w: 120, h: 120, color: '#7c8cff', physics: 'static' },
  circle: { name: 'Daire', g: '◯', w: 100, h: 100, color: '#f472b6', physics: 'dynamic' },
  text: { name: 'Yazı', g: 'T', w: 220, h: 44, color: '#ffffff', physics: 'none', text: 'Merhaba' },
  light: { name: 'Işık', g: '✦', w: 420, h: 420, color: '#ffd27a', physics: 'none' },
  camera: { name: 'Kamera', g: '▣', w: 960, h: 540, color: '#4ade80', physics: 'none' },
};
const TEMPL = {
  py: '"""Lumen Python scripti"""\n\n\nclass Yeni:\n    def on_start(self):\n        pass\n\n    def on_update(self, dt):\n        pass\n',
  cs: 'using System;\n\npublic class Yeni\n{\n    public void OnStart() { }\n    public void OnUpdate(float dt) { }\n}\n',
};

const S = {
  boot: null, uid: '', user: null, projects: [], pid: null, entry: null, data: null, rev: 0, sel: null, dirty: false, seq: 0,
  me: { role: 'owner', perms: ALL }, members: [], playing: false, lastEdit: 0, tab: 'out', curScript: null,
  cam: { x: 0, y: 0, z: 1 }, syncing: false, saveT: null,
};
const can = p => S.me.role === 'owner' || S.me.perms.includes(p);

function toast(msg, kind = '') {
  const t = document.createElement('div'); t.className = 'toast ' + kind; t.textContent = msg;
  $('#toast-root').appendChild(t);
  setTimeout(() => { t.classList.add('bye'); setTimeout(() => t.remove(), 600); }, 3800);
}
function modal(html, wide) {
  const back = document.createElement('div'); back.className = 'modal-back';
  back.innerHTML = `<div class="modal ${wide ? 'wide' : ''}">${html}</div>`;
  $('#modal-root').appendChild(back);
  requestAnimationFrame(() => requestAnimationFrame(() => back.classList.add('show')));
  const close = () => { back.classList.remove('show'); setTimeout(() => back.remove(), 600); };
  back.addEventListener('mousedown', e => { if (e.target === back) close(); });
  const bind = () => $$('[data-close]', back).forEach(b => b.onclick = close);
  bind();
  return { el: back.firstElementChild, back, close, bind, alive: () => document.body.contains(back) && back.classList.contains('show') };
}
const ago = s => s == null ? 'hiç' : s < 15 ? 'az önce' : s < 60 ? s + ' sn önce' : s < 3600 ? Math.floor(s / 60) + ' dk önce' : s < 86400 ? Math.floor(s / 3600) + ' sa önce' : Math.floor(s / 86400) + ' gün önce';
const avColor = n => { let h = 0; for (const c of n || '?') h = (h * 31 + c.charCodeAt(0)) % 360; return `hsl(${h},75%,72%)`; };
const rid = () => Math.random().toString(16).slice(2, 10);

/* ---------- başlangıç ve hesap ---------- */
window.addEventListener('pywebviewready', init);
async function init() {
  const t0 = performance.now();
  S.boot = await call('boot');
  $('#ver-label').textContent = 'Lumen Engine ' + (S.boot.version || '0.2');
  await sleep(Math.max(0, 900 - (performance.now() - t0)));
  $('#splash').classList.add('out');
  setTimeout(() => $('#splash').remove(), 700);
  if (S.boot.error) {
    showAuth('login');
    authMessage(S.boot.error);
    return;
  }
  const firstRunPassword = S.boot.first_run_password;
  delete S.boot.first_run_password;
  if (S.boot.authenticated && S.boot.user) {
    await enterApp(S.boot.user, firstRunPassword);
  } else {
    showAuth('login');
  }
}
function showAuth(section = 'login') {
  $('#auth-view').style.display = 'grid';
  $$('.view').forEach(v => v.classList.remove('active'));
  $$('.auth-section').forEach(s => s.classList.toggle('active', s.id === 'auth-' + section));
  $('#auth-message').textContent = '';
  $('#auth-message').className = 'auth-message';
  const focus = {
    login: '#login-identifier', signup: '#signup-first', recover: '#recover-identifier',
    'force-password': '#force-current'
  }[section];
  if (focus) setTimeout(() => $(focus)?.focus(), 100);
}
function authMessage(message, bad = true) {
  const el = $('#auth-message');
  el.textContent = message || '';
  el.className = 'auth-message ' + (bad ? 'bad' : 'good');
}
function authBusy(button, busy) {
  if (!button) return;
  button.disabled = !!busy;
  button.classList.toggle('off', !!busy);
}
async function enterApp(user, firstRunPassword = null) {
  S.user = user || S.boot?.user || null;
  if (!S.user) return showAuth('login');
  if (S.user.must_change_password) {
    $('#auth-view').style.display = 'grid';
    showAuth('force-password');
    if (firstRunPassword) {
      $('#force-current').value = firstRunPassword;
      authMessage('Bu kurulum için yeni bir yönetici hesabı oluşturuldu. Devam etmek için kendi şifreni belirle.', false);
    }
    return;
  }
  S.uid = S.user.id;
  S.boot = Object.assign({}, S.boot || {}, {
    authenticated: true, user: S.user, user_id: S.user.id,
    user_name: S.user.full_name, email: S.user.email || ''
  });
  $('#auth-view').style.display = 'none';
  $('#profile-name').textContent = S.user.full_name || 'Kullanıcı';
  $('#profile-email').textContent = S.user.email || (S.user.is_admin ? 'Yönetici hesabı' : '');
  $('#profile-avatar').textContent = (S.user.first_name || 'L').slice(0, 1).toUpperCase();
  $('.admin-nav').style.display = S.user.is_admin ? '' : 'none';
  await refreshProjects();
  fillSettings();
  go('home');
  pane('projects');
  checkAvailableUpdate(true);
  if (!updateCheckTimer) updateCheckTimer = setInterval(() => { if (S.user) checkAvailableUpdate(false); }, 180000);
}
$$('[data-auth]').forEach(b => b.onclick = () => showAuth(b.dataset.auth));

$('#login-submit').onclick = async () => {
  const b = $('#login-submit'); authBusy(b, true); authMessage('');
  const r = await call('login_account', $('#login-identifier').value.trim(), $('#login-password').value);
  authBusy(b, false);
  if (r.error) return authMessage(r.error);
  $('#login-password').value = '';
  S.boot = await call('boot');
  await enterApp(r.user);
};

$('#signup-submit').onclick = async () => {
  const b = $('#signup-submit'); authBusy(b, true); authMessage('');
  const pass = $('#signup-password').value, confirm = $('#signup-confirm').value;
  if (pass !== confirm) { authBusy(b, false); return authMessage('Şifreler aynı değil.'); }
  const r = await call('register_account', $('#signup-email').value.trim(), $('#signup-first').value.trim(),
    $('#signup-last').value.trim(), $('#signup-dob').value, pass);
  authBusy(b, false);
  if (r.error) return authMessage(r.error);
  ['#signup-password', '#signup-confirm'].forEach(x => $(x).value = '');
  S.boot = await call('boot');
  authMessage('Hesabın oluşturuldu.', false);
  await enterApp(r.user);
};

$('#recover-submit').onclick = async () => {
  const b = $('#recover-submit'); authBusy(b, true); authMessage('');
  const pass = $('#recover-password').value;
  if (pass !== $('#recover-confirm').value) { authBusy(b, false); return authMessage('Yeni şifreler aynı değil.'); }
  const r = await call('recover_account', $('#recover-identifier').value.trim(), $('#recover-dob').value,
    $('#recover-last').value.trim(), pass);
  authBusy(b, false);
  if (r.error) return authMessage(r.error);
  ['#recover-password', '#recover-confirm'].forEach(x => $(x).value = '');
  showAuth('login');
  $('#login-identifier').value = $('#recover-identifier').value.trim();
  authMessage('Şifre yenilendi. Yeni şifrenle giriş yap.', false);
};

$('#force-submit').onclick = async () => {
  const b = $('#force-submit'); authBusy(b, true); authMessage('');
  const pass = $('#force-password').value;
  if (pass !== $('#force-confirm').value) { authBusy(b, false); return authMessage('Yeni şifreler aynı değil.'); }
  const r = await call('change_password', $('#force-current').value, pass);
  authBusy(b, false);
  if (r.error) return authMessage(r.error);
  ['#force-current', '#force-password', '#force-confirm'].forEach(x => $(x).value = '');
  S.boot = await call('boot');
  await enterApp(r.user);
};

$('#btn-logout').onclick = async () => {
  if (S.pid) await leaveEditor();
  await call('logout_account');
  S.user = null; S.uid = ''; S.projects = [];
  go('home');
  showAuth('login');
  $('#login-password').value = '';
};

function go(name) {
  $$('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + name));
}
const TITLES = { projects: 'Projeler', installs: 'Kurulumlar', settings: 'Ayarlar', admin: 'Yönetim paneli' };
function pane(n) {
  $$('.nav-item').forEach(b => b.classList.toggle('active', b.dataset.pane === n));
  $$('.pane').forEach(p => p.classList.toggle('active', p.id === 'pane-' + n));
  $('#home-title').textContent = TITLES[n];
  $('#btn-new').style.display = n === 'projects' ? '' : 'none';
  if (n === 'installs') renderInstalls();
  if (n === 'admin' && S.user?.is_admin) loadAdmin();
}
$$('.nav-item').forEach(b => b.onclick = () => pane(b.dataset.pane));

/* ---------- projeler ---------- */
async function refreshProjects() { S.projects = await call('list_projects'); if (!Array.isArray(S.projects)) S.projects = []; renderProjects(); }
function renderProjects() {
  const g = $('#proj-grid');
  if (!S.projects.length) { g.innerHTML = '<div class="empty"><h3>Henüz proje yok</h3><p style="margin-top:6px">Sağ üstteki “Proje yarat” ile başla ya da paylaşım koduyla bir proje al.</p></div>'; return; }
  g.innerHTML = S.projects.map((p, i) => `
    <div class="card proj" data-id="${p.id}" style="--i:${i}">
      <div class="thumb"><img src="logo.png" alt=""></div>
      <button class="btn icon-btn del" data-del="${p.id}" title="Listeden kaldır">✕</button>
      <div class="info"><h3>${esc(p.name)}</h3><div class="path muted">${esc(p.path)}</div>
        <div class="row" style="gap:6px;flex-wrap:wrap">
          ${p.shared ? `<span class="badge">${p.role === 'owner' ? 'Paylaşılıyor' : 'Paylaşılan · ' + (ROLE_L[p.role] || '')}</span>` : '<span class="badge gray">Yerel</span>'}
          ${p.exists === false ? '<span class="badge warn">Dosya yok</span>' : ''}
        </div></div></div>`).join('');
  $$('.proj', g).forEach(c => c.onclick = e => {
    if (e.target.closest('[data-del]')) return;
    openProject(c.dataset.id);
  });
  $$('[data-del]', g).forEach(b => b.onclick = () => removeProject(b.dataset.del));
}
function removeProject(id) {
  const p = S.projects.find(x => x.id === id);
  const m = modal(`<h2>Projeyi listeden kaldır</h2><p class="muted" style="margin-top:6px">“${esc(p.name)}” listeden kalkar. Dosyalar diskte kalsın mı?</p>
    <div class="actions"><button class="btn" data-close>Vazgeç</button><button class="btn" id="rm-keep">Dosyalar kalsın</button><button class="btn danger" id="rm-del">Dosyaları da sil</button></div>`);
  $('#rm-keep', m.el).onclick = async () => { await call('remove_project', id, false); m.close(); refreshProjects(); };
  $('#rm-del', m.el).onclick = async () => { await call('remove_project', id, true); m.close(); refreshProjects(); };
}
$('#btn-new').onclick = () => {
  const m = modal(`<h2>Yeni proje</h2><p class="muted small">Proje klasörü seçtiğin konumda oluşturulur.</p>
    <label>Proje adı</label><input type="text" id="np-name" maxlength="40" placeholder="Örn: Uzay Macerası">
    <label>Konum</label><div class="row"><input type="text" id="np-path"><button class="btn" id="np-browse">Gözat</button></div>
    <div class="actions"><button class="btn" data-close>İptal</button><button class="btn pri magnetic" id="np-ok">Yarat</button></div>`);
  $('#np-path', m.el).value = S.boot.default_dir; setTimeout(() => $('#np-name', m.el).focus(), 500);
  $('#np-browse', m.el).onclick = async () => { const f = await call('pick_folder', $('#np-path', m.el).value); if (typeof f === 'string') $('#np-path', m.el).value = f; };
  $('#np-ok', m.el).onclick = async () => {
    const r = await call('create_project', $('#np-name', m.el).value, $('#np-path', m.el).value);
    if (r.error) return toast(r.error, 'err');
    m.close(); await refreshProjects(); toast('Proje oluşturuldu', 'ok');
  };
};

/* ---------- paylaşım ---------- */
$('#btn-share').onclick = () => shareModal();
function shareModal(preselect) {
  const m = modal(`<div class="step" id="sh-home"><h2>Paylaşım</h2><p class="muted small">Ne yapmak istiyorsun?</p>
    <div class="opts"><button class="opt" id="sh-get"><svg viewBox="0 0 24 24"><path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2"/></svg><b>Kodu al</b><span>Bir projeyi almak için 6 haneli kod oluştur</span></button>
    <button class="opt" id="sh-send"><svg viewBox="0 0 24 24"><path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/></svg><b>Kodu ilet</b><span>Projeni kodu yazarak birine gönder</span></button></div></div>`);
  const body = m.el;
  $('#sh-get', body).onclick = () => receiveFlow(m);
  $('#sh-send', body).onclick = () => sendFlow(m, preselect);
  if (preselect) sendFlow(m, preselect);
}
function receiveFlow(m) {
  m.el.innerHTML = `<div class="step"><h2>Kodu al</h2><p class="muted small">Adını yaz; sana 6 haneli tek kullanımlık bir kod verilecek.</p>
    <label>Adın</label><input type="text" id="rc-name" maxlength="40"><div class="actions"><button class="btn" data-close>İptal</button><button class="btn pri magnetic" id="rc-go">Kod oluştur</button></div></div>`;
  m.bind(); const inp = $('#rc-name', m.el); inp.value = S.boot.user_name; setTimeout(() => inp.focus(), 400);
  $('#rc-go', m.el).onclick = async () => {
    const r = await call('share_receive_start', inp.value);
    if (r.error) return toast(r.error, 'err');
    S.boot.user_name = inp.value;
    let left = r.ttl || 600; const code = r.code;
    m.el.innerHTML = `<div class="step"><h2>Kodun hazır</h2><p class="muted small">Bu kodu projeyi gönderecek kişiye ilet. 10 dakika geçerli.</p>
      <div class="codebox">${code.split('').map((c, i) => `<b style="animation-delay:${i * 90}ms">${c}</b>`).join('')}</div>
      <p class="muted small" style="text-align:center"><span class="pulse"></span>&nbsp; Gönderen bekleniyor… <span id="rc-left"></span></p>
      <div class="actions"><button class="btn" id="rc-copy">Kodu kopyala</button><button class="btn" data-close>İptal</button></div></div>`;
    m.bind();
    $('#rc-copy', m.el).onclick = () => { navigator.clipboard?.writeText(code); toast('Kod kopyalandı', 'ok'); };
    const tick = setInterval(() => { left--; const el = $('#rc-left', m.el); if (el) el.textContent = `(${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')})`; }, 1000);
    while (m.alive()) {
      await sleep(1300);
      if (!m.alive()) break;
      const p = await call('share_receive_poll', code);
      if (p.status === 'ready') {
        clearInterval(tick);
        m.el.innerHTML = `<div class="success"><svg viewBox="0 0 24 24"><path d="M5 13l4 4L19 7"/></svg><h2 style="margin-top:14px">Proje alındı</h2><p class="muted">“${esc(p.project.name)}” · ${esc(ROLE_L[p.project.role] || '')}</p></div>`;
        refreshProjects(); setTimeout(m.close, 1900); return;
      }
      if (p.status === 'expired') { clearInterval(tick); toast('Kodun süresi doldu', 'err'); m.close(); return; }
      if (p.error && !p.offline) { clearInterval(tick); toast(p.error, 'err'); m.close(); return; }
    }
    clearInterval(tick);
  };
}
function permBoxes(prefix, perms, enabled) {
  return ALL.map(p => `<label class="chk"><input type="checkbox" data-p="${p}" ${perms.includes(p) ? 'checked' : ''} ${(!enabled || p === 'view') ? 'disabled' : ''}>${PERM_L[p]}</label>`).join('');
}
function sendFlow(m, preselect) {
  const mine = S.projects.filter(p => p.role === 'owner' || (p.perms || []).includes('manage'));
  if (!mine.length) { toast('Paylaşabileceğin proje yok', 'err'); m.close(); return; }
  m.el.innerHTML = `<div class="step"><h2>Kodu ilet</h2><p class="muted small">Alıcının sana verdiği 6 haneli kodu yaz, projeyi ve yetkilerini seç.</p>
    <label>Kod</label><input type="text" class="codein" id="sd-code" maxlength="6" inputmode="numeric" placeholder="······">
    <label>Paylaşılacak proje</label><select id="sd-proj">${mine.map(p => `<option value="${p.id}" ${p.id === preselect ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select>
    <label>Alıcının görünen adı</label><input type="text" id="sd-name" maxlength="40" placeholder="Örn: Ali">
    <label>Rütbe</label><select id="sd-role"><option value="admin">Yönetici</option><option value="editor" selected>Editör</option><option value="viewer">İzleyici</option><option value="custom">Özel</option></select>
    <div id="sd-perms" style="margin-top:6px"></div>
    <div class="actions"><button class="btn" data-close>İptal</button><button class="btn pri magnetic" id="sd-go">Gönder</button></div></div>`;
  m.bind(); const role = $('#sd-role', m.el), pb = $('#sd-perms', m.el);
  const draw = () => { const cust = role.value === 'custom'; const cur = cust ? ($$('[data-p]:checked', pb).map(x => x.dataset.p).concat('view')) : PRESET[role.value]; pb.innerHTML = permBoxes('sd', cur, cust); };
  role.onchange = draw; draw();
  $('#sd-code', m.el).addEventListener('input', e => e.target.value = e.target.value.replace(/\D/g, ''));
  setTimeout(() => $('#sd-code', m.el).focus(), 400);
  $('#sd-go', m.el).onclick = async () => {
    const perms = $$('[data-p]', pb).filter(x => x.checked || x.dataset.p === 'view').map(x => x.dataset.p);
    const r = await call('share_send', $('#sd-code', m.el).value, $('#sd-proj', m.el).value, role.value, perms, $('#sd-name', m.el).value);
    if (r.error) return toast(r.error, 'err');
    m.el.innerHTML = `<div class="success"><svg viewBox="0 0 24 24"><path d="M5 13l4 4L19 7"/></svg><h2 style="margin-top:14px">Gönderildi</h2><p class="muted">Proje alıcıya iletildi.</p></div>`;
    refreshProjects(); setTimeout(m.close, 1700);
  };
}

/* ---------- kurulumlar / ayarlar ---------- */
S.pendingUpdate = null;
let updatePollTimer = null;
let updateCheckTimer = null;
async function checkAvailableUpdate(silent = false) {
  const r = await call('check_updates');
  if (r && r.available && r.update) {
    S.pendingUpdate = r.update;
    if (!silent) toast('Yeni sürüm hazır: ' + r.update.version + ' · Kurulumlar bölümünden güncelleyebilirsin.', 'ok');
  } else if (r && r.error && !r.offline && !silent) {
    toast(r.error, 'err');
  }
  return r;
}
function updateOfferMarkup(update) {
  if (!update) return '<div class="update-offer muted">Şu anda yayınlanmış yeni bir sürüm yok.</div>';
  return `<div class="update-offer">
    <div class="update-offer-head"><div><span class="update-kicker">YENİ GÜNCELLEME</span><h2>${esc(update.title || 'Lumen Engine güncellemesi')} · ${esc(update.version)}</h2></div><span class="badge ok">Hazır</span></div>
    <p class="update-notes">${esc(update.notes || 'Performans ve kararlılık güncellemesi.')}</p>
    <div class="update-meta">Paket boyutu: ${Math.max(1, Math.round((update.size_bytes || 0) / 1024 / 1024))} MB</div>
    <div class="update-progress" id="update-progress" style="display:none"><div><i id="update-progress-bar"></i></div><span id="update-progress-text">Hazırlanıyor…</span></div>
    <div class="actions"><button class="btn pri" id="update-install-now">Şimdi güncelle</button><button class="btn" id="update-defer">24 saat ertele</button></div>
  </div>`;
}
async function startUpdateInstall(update) {
  const r = await call('install_update', update.id, update.version);
  if (r.error) return toast(r.error, 'err');
  const progress = $('#update-progress');
  if (progress) progress.style.display = 'block';
  $('#update-install-now')?.classList.add('off');
  toast('Güncelleme arka planda indiriliyor. Tamamlanınca Lumen yeniden açılacak.', 'ok');
  if (updatePollTimer) clearInterval(updatePollTimer);
  updatePollTimer = setInterval(async () => {
    const st = await call('update_task_status');
    if ($('#update-progress-bar')) $('#update-progress-bar').style.width = (st.percent || 0) + '%';
    if ($('#update-progress-text')) $('#update-progress-text').textContent = st.message || 'Güncelleniyor…';
    if (st.state === 'error') {
      clearInterval(updatePollTimer); updatePollTimer = null;
      toast(st.error || 'Güncelleme başarısız oldu.', 'err');
      $('#update-install-now')?.classList.remove('off');
    }
  }, 650);
}
async function renderInstalls() {
  const vs = await call('list_versions'); const el = $('#ver-list');
  if (!Array.isArray(vs)) return;
  const cloud = await call('check_updates');
  const update = cloud && cloud.available ? cloud.update : null;
  if (update) S.pendingUpdate = update;
  el.innerHTML = `<div id="cloud-update-card">${updateOfferMarkup(update)}</div>` + vs.map((v, i) => `<div class="card ver-card" style="animation:cardIn .8s var(--ease) ${i * 90}ms backwards" data-v="${v.version}">
    <div class="vn">${esc(v.version)}</div><div class="vi"><h3>Lumen Engine ${esc(v.version)} ${v.current ? '<span class="badge ok" style="margin-left:6px">Çalışan sürüm</span>' : ''}</h3>
    <div class="muted small">${esc(v.notes || '')}</div><div class="prog-slot"></div></div>
    ${v.current ? '<span class="badge ok">Yüklü</span>' : (v.available ? '<button class="btn pri magnetic" data-inst>İndir</button>' : '<span class="badge gray">Yakında</span>')}</div>`).join('');
  if (update) {
    $('#update-install-now', el).onclick = () => startUpdateInstall(update);
    $('#update-defer', el).onclick = async () => {
      const r = await call('defer_update', update.id, 24);
      if (r.error) return toast(r.error, 'err');
      $('#cloud-update-card').innerHTML = '<div class="update-offer muted">Güncelleme 24 saat ertelendi.</div>';
      toast('Güncelleme 24 saat ertelendi.', 'ok');
    };
  }
  $$('[data-inst]', el).forEach(b => b.onclick = async () => {
    const card = b.closest('.card'), ver = card.dataset.v;
    const f = await call('pick_folder'); if (typeof f !== 'string') return;
    $('.prog-slot', card).innerHTML = '<div class="shim"></div>'; b.classList.add('off');
    const r = await call('install_version', ver, f);
    $('.prog-slot', card).innerHTML = ''; b.classList.remove('off');
    if (r.error) return toast(r.error, 'err');
    toast('İndirildi: ' + r.path, 'ok'); call('open_folder', r.path);
  });
}
function fillSettings() {
  $('#set-name').value = S.user?.full_name || S.boot.user_name || ''; $('#set-email').value = S.user?.email || '—'; $('#set-relay').value = S.boot.relay;
  $('#set-ips').innerHTML = (S.boot.hosting ? 'Bu bilgisayar sunucu olarak çalışıyor. ' : '') +
    (S.boot.ips.length ? 'Diğerleri şu adresi yazabilir: ' + S.boot.ips.map(i => `<b>http://${i}:${S.boot.port}</b>`).join(', ') : '');
}
$('#set-save').onclick = async () => {
  const r = await call('set_settings', $('#set-name').value, $('#set-relay').value);
  if (r.error) return toast(r.error, 'err');
  S.boot = r;
  if (!r.authenticated) { toast('Sunucu değişti. Yeni sunucuda tekrar giriş yap.', 'ok'); return showAuth('login'); }
  fillSettings(); toast('Kaydedildi', 'ok');
};
$('#set-ping').onclick = async () => { const r = await call('ping'); toast(r.ok ? 'Sunucuya bağlandı ✓' : 'Bağlanamadı: ' + (r.error || ''), r.ok ? 'ok' : 'err'); };


/* ---------- yönetim paneli ---------- */
S.adminData = null;
const stamp = ts => ts ? new Date(ts * 1000).toLocaleString('tr-TR') : '—';
const eventNames = {
  account_created: 'Hesap oluşturuldu', login_success: 'Başarılı giriş', login_failed: 'Başarısız giriş',
  login_blocked: 'Giriş geçici engellendi', logout: 'Çıkış', password_recovered: 'Şifre kurtarıldı',
  password_recovery_failed: 'Kurtarma başarısız', password_changed: 'Şifre değiştirildi',
  project_create: 'Proje oluşturuldu', project_open: 'Proje açıldı', project_save: 'Proje kaydedildi',
  project_delete: 'Proje silindi', project_build: 'Build çalıştırıldı',
  project_share_send: 'Proje paylaşıldı', project_share_receive: 'Paylaşılan proje alındı',
  project_shared: 'Paylaşım bağlantısı kuruldu', update_published: 'Güncelleme yayınlandı',
  update_rescheduled: 'Güncelleme yayını ertelendi', update_canceled: 'Güncelleme iptal edildi',
  admin_role_changed: 'Yönetici rolü değiştirildi', account_disabled: 'Hesap devre dışı bırakıldı',
  account_enabled: 'Hesap etkinleştirildi', sessions_revoked: 'Oturumlar kapatıldı',
  admin_password_reset: 'Yönetici şifre sıfırladı', admin_profile_updated: 'Hesap profili güncellendi', login_disabled_account: 'Devre dışı hesaptan giriş denemesi'
};
async function loadAdmin() {
  if (!S.user?.is_admin) return;
  const root = $('#admin-root');
  root.innerHTML = '<div class="empty"><h3>Yönetim verileri alınıyor…</h3></div>';
  const r = await call('admin_overview');
  if (r.error) { root.innerHTML = `<div class="empty"><h3>Veriler yüklenemedi</h3><p class="muted">${esc(r.error)}</p></div>`; return; }
  S.adminData = r;
  renderAdmin(r);
}
function eventRows(events, users, limit = 60) {
  const names = new Map((users || []).map(u => [u.id, u.full_name]));
  return (events || []).slice(0, limit).map(e => {
    const details = e.details || {};
    const actor = names.get(e.actor_id || e.target_user_id) || (e.actor_id || e.target_user_id ? 'Hesap' : 'Bilinmeyen');
    const info = details.project_name || details.identifier || details.name || details.method || '';
    const status = e.ok === false ? '<span class="badge warn">Başarısız</span>' : '<span class="badge gray">Kayıt</span>';
    return `<tr><td>${esc(stamp(e.time))}</td><td>${esc(eventNames[e.type] || e.type)}</td><td>${esc(actor)}</td><td>${esc(info)}</td><td>${status}</td></tr>`;
  }).join('');
}
function renderAdmin(data) {
  const root = $('#admin-root');
  const users = data.users_list || [];
  root.innerHTML = `
    <div class="admin-toolbar"><div><h2>Yönetim merkezi</h2><p class="muted small">Hesap kayıtları, oturum denemeleri ve proje hareketleri</p></div>
      <button class="btn" id="admin-refresh">Yenile</button></div>
    <div class="admin-stats">
      <div class="admin-stat"><span>Toplam hesap</span><b>${Number(data.users || 0)}</b></div>
      <div class="admin-stat"><span>24 saatte başarılı giriş</span><b>${Number(data.logins_24h || 0)}</b></div>
      <div class="admin-stat"><span>24 saatte başarısız giriş</span><b>${Number(data.failed_24h || 0)}</b></div>
      <div class="admin-stat"><span>İzlenen proje</span><b>${Number(data.projects || 0)}</b></div>
      <div class="admin-stat"><span>Geçerli oturum</span><b>${Number(data.active_sessions || 0)}</b></div>
    </div>
    <div class="admin-section">
      <div class="admin-toolbar"><div><h3>Hesaplar</h3><p class="muted small">${users.length} kayıtlı kullanıcı</p></div>
        <input id="admin-search" class="admin-search" placeholder="Ad, soyad veya Gmail ara"></div>
      <div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Hesap</th><th>Gmail</th><th>Rol</th><th>Durum</th><th>Oluşturuldu</th><th>Girişler</th><th>Proje</th></tr></thead>
      <tbody id="admin-users">${users.map(u => `<tr class="admin-user-row" data-user="${esc(u.id)}" data-search="${esc((u.full_name+' '+u.email).toLowerCase())}">
        <td><b>${esc(u.full_name)}</b></td><td>${esc(u.email || '—')}</td><td>${u.is_admin ? '<span class="badge ok">Yönetici</span>' : '<span class="badge gray">Üye</span>'}</td><td>${u.is_disabled ? '<span class="badge warn">Devre dışı</span>' : '<span class="badge ok">Etkin</span>'}</td>
        <td>${esc(stamp(u.created_at))}</td><td>${Number(u.login_count || 0)} <small class="muted">/ ${Number(u.failed_login_count || 0)} hatalı</small></td><td>${Number(u.projects_count || 0)}</td></tr>`).join('')}</tbody></table></div>
    </div>
    <div class="admin-section"><div class="admin-toolbar"><div><h3>Son sistem hareketleri</h3><p class="muted small">Başarılı ve başarısız denemeler dahil, son 80 kayıt</p></div></div>
      <div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Tarih</th><th>İşlem</th><th>Hesap</th><th>Ayrıntı</th><th>Durum</th></tr></thead><tbody>${eventRows(data.recent_events, users, 80)}</tbody></table></div>
    </div>
    <div class="admin-section admin-update-section">
      <div class="admin-toolbar"><div><h3>Güncelleme yayın merkezi</h3><p class="muted small">install_update klasörüne yeni dosyaları koy, sürümü belirle ve yayınla.</p></div><button class="btn" id="admin-open-update-folder">install_update klasörünü aç</button></div>
      <div class="update-form-grid">
        <div><label>Güncelleme adı</label><input id="admin-update-title" type="text" maxlength="90" placeholder="Örn. Lumen Engine 0.4 Kararlılık"></div>
        <div><label>Sürüm</label><input id="admin-update-version" type="text" maxlength="24" placeholder="0.4"></div>
        <div class="wide"><label>Açıklama / değişiklikler</label><textarea id="admin-update-notes" rows="3" placeholder="Bu güncellemede neler değişti?"></textarea></div>
        <div class="wide"><label>Yayın tarihi (boş bırakırsan hemen yayınlanır)</label><input id="admin-update-date" type="datetime-local"></div>
      </div>
      <div class="actions"><button class="btn pri" id="admin-publish-update">Paketi yükle ve yayınla</button></div>
      <p class="admin-note">Paket kökünde yalnızca engine, tools ve assets klasörleri olmalı. ZIP sunucuya aktarılır; kullanıcıların uygulaması yayın saati gelince güncellemeyi görür. Şifreler ve kurtarma doğrulayıcıları panelde gösterilmez.</p>
      <h3 style="margin-top:20px">Yayınlanan / planlanan paketler</h3><div id="admin-updates-list" class="admin-updates-list"><p class="muted small">Yükleniyor…</p></div>
    </div>
    <div class="admin-note">Gizlilik: Şifreler ve doğum tarihi/soyadı doğrulayıcıları yönetici görünümüne açılmaz. Proje verileri ve hesap etkinlikleri yönetici denetimine açıktır.</div>`;
  $('#admin-refresh').onclick = loadAdmin;
  $('#admin-open-update-folder').onclick = async () => {
    const r = await call('open_install_update_folder');
    if (r.error) return toast(r.error + (r.path ? ' · ' + r.path : ''), 'err');
    toast('install_update klasörü açıldı.', 'ok');
  };
  $('#admin-publish-update').onclick = async () => {
    const title = $('#admin-update-title').value.trim();
    const version = $('#admin-update-version').value.trim();
    const notes = $('#admin-update-notes').value.trim();
    const raw = $('#admin-update-date').value;
    const when = raw ? new Date(raw).getTime() / 1000 : 0;
    if (!title || !version) return toast('Güncelleme adı ve sürümü gerekli.', 'err');
    const btn = $('#admin-publish-update'); btn.classList.add('off'); btn.textContent = 'Paket yükleniyor…';
    const r = await call('admin_publish_update', title, version, notes, when);
    btn.classList.remove('off'); btn.textContent = 'Paketi yükle ve yayınla';
    if (r.error) return toast(r.error, 'err');
    toast('Güncelleme yayınlandı: ' + version, 'ok');
    $('#admin-update-title').value = ''; $('#admin-update-version').value = ''; $('#admin-update-notes').value = ''; $('#admin-update-date').value = '';
    renderAdminUpdates();
  };
  renderAdminUpdates();
  $('#admin-search').oninput = e => {
    const q = e.target.value.trim().toLowerCase();
    $$('.admin-user-row', root).forEach(row => row.style.display = row.dataset.search.includes(q) ? '' : 'none');
  };
  $$('.admin-user-row', root).forEach(row => row.onclick = () => openAdminUser(row.dataset.user));
}
async function renderAdminUpdates() {
  const host = $('#admin-updates-list');
  if (!host) return;
  const r = await call('admin_updates_list');
  if (r.error) { host.innerHTML = `<p class="muted small">${esc(r.error)}</p>`; return; }
  const rows = r.updates || [];
  if (!rows.length) { host.innerHTML = '<p class="muted small">Henüz güncelleme yayınlanmadı.</p>'; return; }
  const statusText = { published: 'Yayında', scheduled: 'Planlandı', canceled: 'İptal edildi' };
  host.innerHTML = `<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Ad / sürüm</th><th>Yayın zamanı</th><th>Boyut</th><th>Durum</th><th>İşlem</th></tr></thead><tbody>
    ${rows.map(u => `<tr><td><b>${esc(u.title)}</b><br><small>${esc(u.version)}</small></td><td>${esc(stamp(u.schedule_at))}</td><td>${Math.max(1,Math.round((u.size_bytes||0)/1048576))} MB</td><td>${esc(statusText[u.status] || u.status)}</td><td>${u.status !== 'canceled' ? `<button class="btn sm" data-delay-update="${esc(u.id)}">1 gün ertele</button> <button class="btn sm danger" data-cancel-update="${esc(u.id)}">İptal</button>` : '—'}</td></tr>`).join('')}
  </tbody></table></div>`;
  $$('[data-delay-update]', host).forEach(b => b.onclick = async () => {
    const r = await call('admin_update_schedule', b.dataset.delayUpdate, Date.now()/1000 + 86400);
    if (r.error) return toast(r.error, 'err');
    toast('Yayın 1 gün ertelendi.', 'ok'); renderAdminUpdates();
  });
  $$('[data-cancel-update]', host).forEach(b => b.onclick = async () => {
    if (!confirm('Bu güncelleme yayınını iptal etmek istiyor musun?')) return;
    const r = await call('admin_update_cancel', b.dataset.cancelUpdate);
    if (r.error) return toast(r.error, 'err');
    toast('Güncelleme yayını iptal edildi.', 'ok'); renderAdminUpdates();
  });
}

async function openAdminUser(uid) {
  const r = await call('admin_user_detail', uid);
  if (r.error) return toast(r.error, 'err');
  const u = r.user, projs = r.projects || [], ev = r.events || [];
  const m = modal(`<div class="admin-detail">
    <div class="admin-toolbar"><div><h2>${esc(u.full_name)}</h2><p class="muted small">${esc(u.email || 'Yönetici hesabı')} · ${u.is_admin ? 'Yönetici' : 'Üye'}</p></div><button class="btn sm" data-close>Kapat</button></div>
    <div class="admin-detail-grid">
      <div><span>Hesap tarihi</span><b>${esc(stamp(u.created_at))}</b></div>
      <div><span>Son giriş</span><b>${esc(stamp(u.last_login))}</b></div>
      <div><span>Başarılı giriş</span><b>${Number(u.login_count || 0)}</b></div>
      <div><span>Başarısız giriş</span><b>${Number(u.failed_login_count || 0)}</b></div>
      <div><span>Proje sayısı</span><b>${Number(u.projects_count || 0)}</b></div>
      <div><span>Hesap durumu</span><b>${u.is_disabled ? 'Devre dışı' : 'Etkin'}</b></div>
    </div>
    <h3>Profil bilgilerini düzenle</h3>
    <div class="admin-profile-edit">
      <div><label>Ad</label><input id="admin-profile-first" type="text" maxlength="60" value="${esc(u.first_name || '')}"></div>
      <div><label>Soyad</label><input id="admin-profile-last" type="text" maxlength="60" value="${esc(u.last_name || '')}"></div>
      <div class="wide"><label>Gmail</label><input id="admin-profile-email" type="text" maxlength="254" value="${esc(u.email || '')}"></div>
      <div class="wide"><label>Yeni doğum tarihi (isteğe bağlı)</label><input id="admin-profile-dob" type="date"><small class="muted">Boş bırakırsan mevcut doğrulama tarihi değişmez. Tarih ekranda gösterilmez, güvenli hash olarak saklanır.</small></div>
    </div>
    <div class="actions"><button class="btn pri" id="admin-save-profile">Profil değişikliklerini kaydet</button></div>
    <p class="admin-note">Kurtarma doğrulaması: ${u.recovery_configured ? 'Ayarlı' : 'Eksik'}. Şifre ve kayıtlı doğum tarihi görünür yapılmaz.</p>
    <h3>Hesap yönetimi</h3>
    <div class="admin-user-actions">
      <button class="btn sm" id="admin-reset-user-password">Geçici şifre oluştur</button>
      <button class="btn sm" id="admin-revoke-user-sessions">Tüm oturumları kapat</button>
      ${uid !== S.user.id ? `<button class="btn sm" id="admin-toggle-user-role">${u.is_admin ? 'Yönetici yetkisini kaldır' : 'Yönetici yap'}</button>` : ''}
      ${!u.is_admin ? `<button class="btn sm ${u.is_disabled ? '' : 'danger'}" id="admin-toggle-user-state">${u.is_disabled ? 'Hesabı etkinleştir' : 'Hesabı devre dışı bırak'}</button>` : ''}
    </div>
    <p class="admin-note">Güvenlik için kayıtlı şifreler ve doğum tarihi doğrulayıcısı gösterilmez. Geçici şifre yalnızca oluşturulduğu anda görüntülenir ve ilk girişte değiştirilmelidir.</p>
    <h3>Proje hareketleri</h3>
    <div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Proje</th><th>Son işlem</th><th>Oluşturuldu</th><th>Güncellendi</th><th></th></tr></thead><tbody>
      ${projs.map(p => `<tr><td>${esc(p.name)}</td><td>${esc(eventNames[p.last_action] || p.last_action || '—')}</td><td>${esc(stamp(p.created_at))}</td><td>${esc(stamp(p.modified_at))}</td><td><button class="btn sm" data-admin-project="${esc(p.project_id)}">Veriyi gör</button></td></tr>`).join('') || '<tr><td colspan="5">Henüz proje kaydı yok.</td></tr>'}
    </tbody></table></div>
    <h3>Hesap denetim geçmişi</h3>
    <div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Tarih</th><th>İşlem</th><th>Ayrıntı</th><th>Durum</th></tr></thead><tbody>
      ${ev.map(e => `<tr><td>${esc(stamp(e.time))}</td><td>${esc(eventNames[e.type] || e.type)}</td><td>${esc((e.details || {}).project_name || (e.details || {}).identifier || '')}</td><td>${e.ok === false ? 'Başarısız' : 'Kayıt'}</td></tr>`).join('') || '<tr><td colspan="4">Kayıt yok.</td></tr>'}
    </tbody></table></div>
  </div>`, true);
  $('#admin-save-profile', m.el)?.addEventListener('click', async () => {
    const profile = {
      first_name: $('#admin-profile-first', m.el).value.trim(),
      last_name: $('#admin-profile-last', m.el).value.trim(),
      email: $('#admin-profile-email', m.el).value.trim(),
      dob: $('#admin-profile-dob', m.el).value
    };
    if (!profile.first_name || !profile.last_name || !profile.email) return toast('Ad, soyad ve Gmail alanları gerekli.', 'err');
    const result = await call('admin_user_action', uid, 'update_profile', profile);
    if (result.error) return toast(result.error, 'err');
    toast('Hesap profili güncellendi. Kullanıcının oturumları kapatıldı.', 'ok');
    m.close(); await loadAdmin(); await openAdminUser(uid);
  });
  $('#admin-reset-user-password', m.el)?.addEventListener('click', async () => {
    if (!confirm('Bu kullanıcı için yeni geçici şifre oluşturulsun mu?')) return;
    const result = await call('admin_user_action', uid, 'reset_password', true);
    if (result.error) return toast(result.error, 'err');
    const value = result.temporary_password || '';
    const passModal = modal(`<div class="admin-detail"><h2>Geçici şifre oluşturuldu</h2><p class="muted small">Şifre yalnızca bu ekranda gösterilir. Kullanıcı ilk girişte yeni şifre belirlemelidir.</p><div class="temp-password" id="temp-password-value">${esc(value)}</div><div class="actions"><button class="btn pri" id="copy-temp-password">Şifreyi kopyala</button><button class="btn" data-close>Kapat</button></div></div>`);
    $('#copy-temp-password', passModal.el).onclick = () => { navigator.clipboard?.writeText(value); toast('Geçici şifre kopyalandı.', 'ok'); };
    await loadAdmin();
  });
  $('#admin-revoke-user-sessions', m.el)?.addEventListener('click', async () => {
    const result = await call('admin_user_action', uid, 'revoke_sessions', true);
    if (result.error) return toast(result.error, 'err');
    toast(`${Number(result.revoked || 0)} oturum kapatıldı.`, 'ok'); m.close(); await openAdminUser(uid); loadAdmin();
  });
  $('#admin-toggle-user-role', m.el)?.addEventListener('click', async () => {
    const result = await call('admin_user_action', uid, 'set_admin', !u.is_admin);
    if (result.error) return toast(result.error, 'err');
    toast(u.is_admin ? 'Yönetici yetkisi kaldırıldı.' : 'Kullanıcı yönetici yapıldı.', 'ok'); m.close(); loadAdmin();
  });
  $('#admin-toggle-user-state', m.el)?.addEventListener('click', async () => {
    const result = await call('admin_user_action', uid, 'set_disabled', !u.is_disabled);
    if (result.error) return toast(result.error, 'err');
    toast(u.is_disabled ? 'Hesap etkinleştirildi.' : 'Hesap devre dışı bırakıldı.', 'ok'); m.close(); loadAdmin();
  });
  $$('[data-admin-project]', m.el).forEach(btn => btn.onclick = async () => {
    const project = await call('admin_project_data', uid, btn.dataset.adminProject);
    if (project.error) return toast(project.error, 'err');
    const p = project.project;
    const detail = modal(`<div class="admin-detail"><div class="admin-toolbar"><div><h2>${esc(p.name)}</h2><p class="muted small">${Number(p.data_size || 0).toLocaleString('tr-TR')} bayt · ${esc(stamp(p.modified_at))}</p></div><button class="btn sm" data-close>Kapat</button></div>
      <pre class="admin-json">${esc(JSON.stringify(p.data, null, 2))}</pre></div>`, true);
  });
}

/* ---------- editör ---------- */
const vp = { c: null, x: null, dpr: 1, w: 0, h: 0, need: true, drag: null, mx: 0, my: 0 };
function norm() {
  const d = S.data; d.scenes = d.scenes?.length ? d.scenes : [{ id: 'main', name: 'Ana Sahne', objects: [] }]; d.scripts = d.scripts || [];
}
const scene = () => S.data.scenes[0];
const sel = () => scene().objects.find(o => o.id === S.sel) || null;
async function openProject(id) {
  const r = await call('open_project', id);
  if (r.error) {
    toast(r.error, 'err');
    if (/oturum/i.test(r.error)) { await call('logout_account'); showAuth('login'); }
    return;
  }
  Object.assign(S, { entry: r.entry, pid: id, data: r.data, rev: r.entry.rev || 0, sel: null, dirty: false, curScript: null, tab: 'out', playing: false, members: [], cam: { x: 0, y: 0, z: 1 } });
  S.me = { role: r.entry.role || 'owner', perms: r.entry.perms || ALL };
  norm(); $('#ed-name').textContent = S.data.name; $('#out').innerHTML = ''; setStatus('');
  out('Proje açıldı: ' + S.data.name, 'info');
  go('editor'); setTab('out');
  setTimeout(() => { resizeVp(); fitCam(); renderAll(); }, 60);
  applyPerms(); startSync();
}
function renderAll() {
  renderExplorer(); renderProps(); renderBar(); vp.need = true;
  const empty = $('#vp-empty');
  if (empty) empty.classList.toggle('show', !scene().objects.length && !S.playing);
}
function setStatus(t) { $('#ed-status').textContent = t; }
function applyPerms() {
  document.body.classList.toggle('ro', !can('edit'));
  $('#code').readOnly = !can('script');
  $('#add-obj').style.display = can('edit') ? '' : 'none';
  $('#ed-members').textContent = S.entry?.shared ? 'Üyeler' : 'Paylaş';
  $('#ed-members').onclick = () => S.entry.shared ? openDrawer() : shareModal(S.pid);
  if (!can('edit') && !can('script')) setStatus('Salt okunur');
}
function out(t, k = 'info') {
  const o = $('#out'), d = document.createElement('div'); d.className = k;
  d.textContent = new Date().toLocaleTimeString('tr-TR') + '  ' + t; o.appendChild(d); o.scrollTop = o.scrollHeight;
}
function markDirty() {
  S.dirty = true; S.seq++; S.lastEdit = Date.now(); vp.need = true; setStatus('Kaydediliyor…');
  clearTimeout(S.saveT); S.saveT = setTimeout(save, 900);
}
async function save(force) {
  if (!S.pid || (!S.dirty && !force)) return;
  if (!can('edit') && !can('script')) return;
  const seq = S.seq, r = await call('save_project', S.pid, S.data);
  if (r.error) { setStatus('Kaydedilemedi'); out(r.error, 'error'); return; }
  if (r.rev) S.rev = r.rev;
  if (seq === S.seq) S.dirty = false;
  setStatus(r.offline ? 'Yerel kaydedildi (çevrimdışı)' : 'Kaydedildi');
}
async function leaveEditor() {
  stopPlay(); clearTimeout(S.saveT); stopSync(); closeDrawer();
  if (S.pid && S.dirty && (can('edit') || can('script'))) await save();
  S.pid = null; go('home'); refreshProjects();
}
$('#ed-back').onclick = leaveEditor;

/* gezgin */
function renderExplorer() {
  const el = $('#explorer'), objs = scene().objects;
  el.innerHTML = `<div class="sec">Sahne · ${esc(scene().name)}</div>` +
    (objs.map(o => `<div class="tree-item ${o.id === S.sel ? 'sel' : ''}" data-o="${o.id}"><span class="g">${(TYPES[o.type] || {}).g || '?'}</span><span class="nm">${esc(o.name)}</span>${can('edit') ? '<span class="x" data-xo>✕</span>' : ''}</div>`).join('') || '<div class="muted small" style="padding:6px 10px">Boş sahne</div>') +
    `<div class="sec">Scriptler ${can('script') ? '<button class="btn sm" id="add-sc">+</button>' : ''}</div>` +
    (S.data.scripts.map(s => `<div class="tree-item ${s.id === S.curScript ? 'sel' : ''}" data-s="${s.id}"><span class="g">${s.lang === 'py' ? 'Py' : 'C#'}</span><span class="nm">${esc(s.name)}</span>${can('script') ? '<span class="x" data-xs>✕</span>' : ''}</div>`).join(''));
  $$('[data-o]', el).forEach(n => n.onclick = e => {
    if (e.target.closest('[data-xo]')) { if (can('edit')) { scene().objects = scene().objects.filter(o => o.id !== n.dataset.o); if (S.sel === n.dataset.o) S.sel = null; markDirty(); renderAll(); } return; }
    S.sel = n.dataset.o; renderExplorer(); renderProps(); vp.need = true;
  });
  $$('[data-s]', el).forEach(n => n.onclick = e => {
    if (e.target.closest('[data-xs]')) { if (can('script')) { S.data.scripts = S.data.scripts.filter(s => s.id !== n.dataset.s); if (S.curScript === n.dataset.s) S.curScript = null; markDirty(); renderExplorer(); renderScript(); } return; }
    openScript(n.dataset.s);
  });
  const a = $('#add-sc', el); if (a) a.onclick = newScript;
}
$('#add-obj').onclick = e => {
  closeMenus(); const b = e.currentTarget.getBoundingClientRect(), mn = document.createElement('div'); mn.className = 'menu';
  mn.style.left = b.left + 'px'; mn.style.top = b.bottom + 6 + 'px';
  mn.innerHTML = Object.entries(TYPES).map(([k, t]) => `<div class="tree-item" data-add="${k}"><span class="g">${t.g}</span>${t.name}</div>`).join('');
  document.body.appendChild(mn);
  $$('[data-add]', mn).forEach(i => i.onclick = () => { addObject(i.dataset.add); closeMenus(); });
  setTimeout(() => document.addEventListener('mousedown', closeMenus, { once: true }), 0);
  mn.addEventListener('mousedown', ev => ev.stopPropagation());
};
function closeMenus() { $$('.menu').forEach(m => m.remove()); }
function addObject(type) {
  if (!can('edit')) return;
  const t = TYPES[type], n = scene().objects.filter(o => o.type === type).length + 1;
  const o = { id: rid(), name: t.name + (n > 1 ? ' ' + n : ''), type, x: Math.round(S.cam.x), y: Math.round(S.cam.y), w: t.w, h: t.h, rot: 0, color: t.color, physics: t.physics, controllable: false, visible: true, text: t.text || '', script: '' };
  scene().objects.push(o); S.sel = o.id; markDirty(); renderAll();
}
function newScript() {
  const m = modal(`<h2>Yeni script</h2><label>Ad</label><input type="text" id="ns-name" maxlength="30" placeholder="Düşman">
    <label>Dil</label><select id="ns-lang"><option value="py">Python (.py)</option><option value="cs">C# (.cs)</option></select>
    <div class="actions"><button class="btn" data-close>İptal</button><button class="btn pri" id="ns-ok">Ekle</button></div>`);
  setTimeout(() => $('#ns-name', m.el).focus(), 400);
  $('#ns-ok', m.el).onclick = () => {
    const nm = ($('#ns-name', m.el).value.trim().replace(/[^\w\-]/g, '') || 'Script'), lang = $('#ns-lang', m.el).value;
    const s = { id: rid(), name: nm + '.' + lang, lang, code: TEMPL[lang].replace(/Yeni/g, nm) };
    S.data.scripts.push(s); markDirty(); m.close(); openScript(s.id);
  };
}

/* özellikler */
function renderProps() {
  const el = $('#props-body'), o = sel();
  if (!o) { el.innerHTML = '<div class="empty small">Bir nesne seç</div>'; return; }
  const num = (k, l) => `<div class="fld"><label data-scrub="${k}">${l}</label><input type="number" data-k="${k}" value="${Math.round((o[k] || 0) * 100) / 100}"></div>`;
  el.innerHTML = `<div class="fld"><label>Ad</label><input type="text" data-k="name" value="${esc(o.name)}"></div>
    <div class="grid2">${num('x', 'X')}${num('y', 'Y')}${num('w', 'Genişlik')}${num('h', 'Yükseklik')}</div>${num('rot', 'Dönüş (°)')}
    <div class="fld"><label>Renk</label><input type="color" data-k="color" value="${o.color}"></div>
    ${o.type === 'text' ? `<div class="fld"><label>Yazı</label><input type="text" data-k="text" value="${esc(o.text)}"></div>` : ''}
    ${(o.type === 'box' || o.type === 'circle') ? `<div class="fld"><label>Fizik</label><select data-k="physics"><option value="none" ${o.physics === 'none' ? 'selected' : ''}>Yok</option><option value="static" ${o.physics === 'static' ? 'selected' : ''}>Sabit</option><option value="dynamic" ${o.physics === 'dynamic' ? 'selected' : ''}>Hareketli (yerçekimi)</option></select></div>
    <label class="chk"><input type="checkbox" data-k="controllable" ${o.controllable ? 'checked' : ''}>Oyuncu kontrolü</label>` : ''}
    <label class="chk"><input type="checkbox" data-k="visible" ${o.visible !== false ? 'checked' : ''}>Görünür</label>
    <div class="fld"><label>Script</label><select data-k="script"><option value="">—</option>${S.data.scripts.map(s => `<option value="${s.id}" ${o.script === s.id ? 'selected' : ''}>${esc(s.name)}</option>`).join('')}</select></div>`;
}
$('#props-body').addEventListener('input', e => {
  const k = e.target.dataset.k, o = sel(); if (!k || !o || !can('edit')) return;
  o[k] = e.target.type === 'checkbox' ? e.target.checked : e.target.type === 'number' ? (parseFloat(e.target.value) || 0) : e.target.value;
  if (k === 'name') renderExplorer(); markDirty();
});
$('#props-body').addEventListener('mousedown', e => {
  const l = e.target.closest('[data-scrub]'), o = sel(); if (!l || !o || !can('edit')) return;
  const k = l.dataset.scrub, sx = e.clientX, v0 = o[k] || 0;
  const mv = ev => { o[k] = Math.round((v0 + (ev.clientX - sx) * (ev.shiftKey ? .1 : 1)) * 100) / 100; l.nextElementSibling.value = o[k]; markDirty(); };
  const up = () => { removeEventListener('mousemove', mv); removeEventListener('mouseup', up); };
  addEventListener('mousemove', mv); addEventListener('mouseup', up);
});
function refreshPropValues() {
  const o = sel(); if (!o) return;
  $$('#props-body input[type=number]').forEach(i => { if (document.activeElement !== i) i.value = Math.round((o[i.dataset.k] || 0) * 100) / 100; });
}

/* script editörü */
function setTab(t) {
  S.tab = t; $$('.tab').forEach(b => b.classList.toggle('active', b.dataset.tab === t));
  $('#dock-out').style.display = t === 'out' ? 'flex' : 'none'; $('#dock-script').style.display = t === 'script' ? 'flex' : 'none';
}
$$('.tab').forEach(b => b.onclick = () => setTab(b.dataset.tab));
function openScript(id) { S.curScript = id; setTab('script'); renderScript(); renderExplorer(); }
function renderScript() {
  const s = S.data.scripts.find(x => x.id === S.curScript);
  $('#code').value = s ? s.code : ''; $('#dock-info').textContent = s ? s.name : ''; gutter();
  $('#code').readOnly = !s || !can('script');
}
function gutter() { const n = $('#code').value.split('\n').length; $('#gut').textContent = Array.from({ length: n }, (_, i) => i + 1).join('\n'); }
$('#code').addEventListener('input', () => {
  const s = S.data.scripts.find(x => x.id === S.curScript); if (!s || !can('script')) return;
  s.code = $('#code').value; gutter(); markDirty();
});
$('#code').addEventListener('scroll', () => { $('#gut').scrollTop = $('#code').scrollTop; });
$('#code').addEventListener('keydown', e => {
  if (e.key === 'Tab') { e.preventDefault(); const t = e.target, a = t.selectionStart; t.setRangeText('    ', a, t.selectionEnd, 'end'); t.dispatchEvent(new Event('input')); }
});

/* görünüm (viewport) */
function resizeVp() {
  const r = $('#vp-wrap').getBoundingClientRect(); if (!r.width) return;
  vp.dpr = window.devicePixelRatio || 1; vp.c.width = r.width * vp.dpr; vp.c.height = r.height * vp.dpr; vp.w = r.width; vp.h = r.height; vp.need = true;
}
function fitCam() {
  const cam = scene().objects.find(o => o.type === 'camera');
  S.cam = cam ? { x: cam.x, y: cam.y, z: Math.min(1, Math.min(vp.w / (cam.w * 1.15), vp.h / (cam.h * 1.15))) } : { x: 0, y: 0, z: 1 };
}
const s2w = (x, y) => [(x - vp.w / 2) / S.cam.z + S.cam.x, (y - vp.h / 2) / S.cam.z + S.cam.y];
function drawVp() {
  requestAnimationFrame(drawVp);
  if (!vp.need || S.playing || !S.pid) return; vp.need = false;
  const c = vp.x, z = S.cam.z; c.setTransform(vp.dpr, 0, 0, vp.dpr, 0, 0); c.clearRect(0, 0, vp.w, vp.h);
  const step = 64 * z * (z < .4 ? 4 : 1), ox = (vp.w / 2 - S.cam.x * z) % step, oy = (vp.h / 2 - S.cam.y * z) % step;
  c.strokeStyle = 'rgba(255,255,255,.045)'; c.lineWidth = 1; c.beginPath();
  for (let x = ox; x < vp.w; x += step) { c.moveTo(Math.round(x) + .5, 0); c.lineTo(Math.round(x) + .5, vp.h); }
  for (let y = oy; y < vp.h; y += step) { c.moveTo(0, Math.round(y) + .5); c.lineTo(vp.w, Math.round(y) + .5); }
  c.stroke();
  c.save(); c.translate(vp.w / 2, vp.h / 2); c.scale(z, z); c.translate(-S.cam.x, -S.cam.y);
  scene().objects.forEach(o => LumenRuntime.drawObject(c, o, { editor: true }));
  const o = sel();
  if (o) {
    c.save(); c.translate(o.x, o.y); c.rotate((o.rot || 0) * Math.PI / 180);
    c.strokeStyle = '#8b9cff'; c.lineWidth = 1.5 / z; c.strokeRect(-o.w / 2, -o.h / 2, o.w, o.h);
    c.fillStyle = '#fff'; c.strokeStyle = '#7c8cff'; const hs = 9 / z; c.fillRect(o.w / 2 - hs / 2, o.h / 2 - hs / 2, hs, hs); c.restore();
  }
  c.restore();
  $('#vp-hud').textContent = `Yakınlık ${Math.round(z * 100)}% · orta tuş/boşluğa sürükle: kaydır · tekerlek: yakınlaş`;
}
function localPt(o, wx, wy) {
  const a = -(o.rot || 0) * Math.PI / 180, dx = wx - o.x, dy = wy - o.y;
  return [dx * Math.cos(a) - dy * Math.sin(a), dx * Math.sin(a) + dy * Math.cos(a)];
}
function pick(wx, wy) {
  const os = scene().objects;
  for (let i = os.length - 1; i >= 0; i--) {
    const o = os[i], [lx, ly] = localPt(o, wx, wy), r = o.type === 'light' ? 12 : 0;
    if (o.type === 'light' ? Math.hypot(lx, ly) < 16 : (Math.abs(lx) <= o.w / 2 && Math.abs(ly) <= o.h / 2)) return o;
  }
  return null;
}
function initVp() {
  vp.c = $('#vp'); vp.x = vp.c.getContext('2d');
  new ResizeObserver(resizeVp).observe($('#vp-wrap'));
  vp.c.addEventListener('mousedown', e => {
    if (S.playing) return;
    const r = vp.c.getBoundingClientRect(), [wx, wy] = s2w(e.clientX - r.left, e.clientY - r.top), o = sel();
    let mode = 'pan', target = null;
    if (o && can('edit') && e.button === 0) { const [lx, ly] = localPt(o, wx, wy); if (Math.hypot(lx - o.w / 2, ly - o.h / 2) < 12 / S.cam.z) { mode = 'size'; target = o; } }
    if (mode === 'pan' && e.button === 0 && !e.altKey) { const h = pick(wx, wy); if (h) { S.sel = h.id; renderExplorer(); renderProps(); if (can('edit')) { mode = 'move'; target = h; } } else { S.sel = null; renderExplorer(); renderProps(); } }
    vp.drag = { mode, o: target, sx: e.clientX, sy: e.clientY, ox: target ? target.x : 0, oy: target ? target.y : 0, ow: target ? target.w : 0, oh: target ? target.h : 0, cx: S.cam.x, cy: S.cam.y, wx, wy };
    vp.need = true;
  });
  addEventListener('mousemove', e => {
    const d = vp.drag; if (!d) return;
    const dx = (e.clientX - d.sx) / S.cam.z, dy = (e.clientY - d.sy) / S.cam.z;
    if (d.mode === 'pan') { S.cam.x = d.cx - dx; S.cam.y = d.cy - dy; }
    else if (d.mode === 'move') { d.o.x = Math.round(d.ox + dx); d.o.y = Math.round(d.oy + dy); markDirty(); refreshPropValues(); }
    else if (d.mode === 'size') { const a = -(d.o.rot || 0) * Math.PI / 180; d.o.w = Math.max(4, Math.round(d.ow + (dx * Math.cos(a) - dy * Math.sin(a)) * 2)); d.o.h = Math.max(4, Math.round(d.oh + (dx * Math.sin(a) + dy * Math.cos(a)) * 2)); markDirty(); refreshPropValues(); }
    vp.need = true;
  });
  addEventListener('mouseup', () => { vp.drag = null; });
  vp.c.addEventListener('wheel', e => {
    e.preventDefault(); const r = vp.c.getBoundingClientRect(), [bx, by] = s2w(e.clientX - r.left, e.clientY - r.top);
    S.cam.z = Math.max(.1, Math.min(4, S.cam.z * (e.deltaY < 0 ? 1.1 : 1 / 1.1)));
    const [ax, ay] = s2w(e.clientX - r.left, e.clientY - r.top); S.cam.x += bx - ax; S.cam.y += by - ay; vp.need = true;
  }, { passive: false });
  drawVp();
}

/* oynat / build */
let rt = null;
function startPlay() {
  if (S.playing) return stopPlay();
  S.playing = true; $('#vp-wrap').parentElement.classList.add('playing'); $('#ed-play').textContent = '■ Durdur'; $('#vp-empty').classList.remove('show');
  resizeVp(); rt = LumenRuntime.start(vp.c, scene(), { dpr: vp.dpr }); out('Oyun başladı', 'ok');
}
function stopPlay() {
  if (!S.playing) return; S.playing = false; rt && rt.stop(); rt = null;
  $('#vp-wrap').parentElement.classList.remove('playing'); $('#ed-play').textContent = '▶ Oynat'; $('#vp-empty').classList.toggle('show', !scene().objects.length); vp.need = true; out('Oyun durdu');
}
$('#ed-play').onclick = startPlay;
$('#ed-build').onclick = async () => {
  setTab('out'); await save(true); out('— Build —'); $('#ed-build').classList.add('off');
  const r = await call('build', S.pid, S.data); $('#ed-build').classList.remove('off');
  if (r.error) { out(r.error, 'error'); return toast(r.error, 'err'); }
  r.log.forEach(l => out(l.t, l.k));
  const d = document.createElement('div'); d.className = 'info'; d.innerHTML = '<a href="#" id="open-out">Build klasörünü aç</a>'; $('#out').appendChild(d);
  $('#open-out').onclick = ev => { ev.preventDefault(); call('open_folder', r.out); }; $('#out').scrollTop = 1e9;
  toast(r.ok ? 'Build başarılı' : 'Build hatalı', r.ok ? 'ok' : 'err');
};
document.addEventListener('keydown', e => {
  if (!S.pid) return;
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
  if (e.key === 'Escape') stopPlay();
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); save(true); }
  if (typing || S.playing || !can('edit')) return;
  if (e.key === 'Delete' && S.sel) { scene().objects = scene().objects.filter(o => o.id !== S.sel); S.sel = null; markDirty(); renderAll(); }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'd' && sel()) { e.preventDefault(); const c = JSON.parse(JSON.stringify(sel())); c.id = rid(); c.name += ' kopya'; c.x += 24; c.y += 24; scene().objects.push(c); S.sel = c.id; markDirty(); renderAll(); }
});

/* ---------- eş zamanlama & üyeler ---------- */
let syncTimer = null;
function startSync() { stopSync(); if (!S.entry.shared) return; syncTimer = setInterval(syncTick, 2500); syncTick(); }
function stopSync() { clearInterval(syncTimer); syncTimer = null; }
async function syncTick() {
  if (!S.pid || !S.entry.shared || S.syncing) return;
  S.syncing = true;
  const active = Date.now() - S.lastEdit < 6000 || S.playing;
  const act = S.playing ? 'Oyunu test ediyor' : active ? (S.tab === 'script' ? 'Script yazıyor' : 'Sahneyi düzenliyor') : '';
  const pid = S.pid, r = await call('sync', pid, S.rev, act, active);
  S.syncing = false; if (S.pid !== pid) return;
  if (r.kicked) { toast('Bu projeden çıkarıldın', 'err'); S.entry.shared = false; await leaveEditor(); return; }
  if (r.offline || r.error) { setStatus('Çevrimdışı'); return; }
  if (r.role !== S.me.role || JSON.stringify(r.perms) !== JSON.stringify(S.me.perms)) {
    S.me = { role: r.role, perms: r.perms }; applyPerms(); renderExplorer(); renderProps(); toast('Yetkilerin güncellendi: ' + (ROLE_L[r.role] || ''), 'ok');
  }
  if (r.data && !S.dirty && !vp.drag) {
    S.data = r.data; S.rev = r.rev; norm(); if (!sel()) S.sel = null;
    renderExplorer(); renderProps(); vp.need = true; if (S.curScript && document.activeElement !== $('#code')) renderScript();
    setStatus('Güncellendi');
  } else if (!r.data && r.rev === S.rev && !S.dirty && $('#ed-status').textContent === 'Çevrimdışı') setStatus('Bağlı');
  S.members = r.members || []; renderBar();
  if ($('#drawer').classList.contains('show') && !$('#drawer').contains(document.activeElement)) renderMembers();
}
function renderBar() {
  const el = $('#ed-avs'); el.innerHTML = S.members.slice(0, 5).map(m => `<div class="av ${m.online ? 'on' : ''}" style="background:${avColor(m.name)}" title="${esc(m.name)}">${esc((m.name || '?')[0].toUpperCase())}</div>`).join('');
}
function openDrawer() { renderMembers(); $('#drawer').classList.add('show'); }
function closeDrawer() { $('#drawer').classList.remove('show'); }
function renderMembers() {
  const d = $('#drawer'), mine = S.uid, canM = can('manage');
  d.innerHTML = `<div class="row" style="justify-content:space-between"><h2>Üyeler</h2><button class="btn sm" id="dr-close">Kapat</button></div>
    <p class="muted small" style="margin-top:4px">${S.members.length} üye · ${S.members.filter(m => m.online).length} çevrimiçi</p>
    ${canM ? '<button class="btn pri" style="margin-top:14px;width:100%" id="dr-share">+ Yeni kişiye paylaş</button>' : ''}
    ${S.members.map((m, i) => {
      const me = m.uid === mine, edit = canM && !me && m.role !== 'owner' && (S.me.role === 'owner' || m.role !== 'admin');
      return `<div class="mem" data-u="${m.uid}" style="animation-delay:${i * 60}ms"><div class="top"><div class="av ${m.online ? 'on' : ''}" style="background:${avColor(m.name)}">${esc((m.name || '?')[0].toUpperCase())}</div>
      <div class="nm"><b>${esc(m.name)} ${me ? '<span class="badge gray">Sen</span>' : ''}</b>
      <div class="st ${m.online ? 'on' : ''}">${m.online ? '● Çevrimiçi' + (m.activity ? ' · ' + esc(m.activity) : ' · beklemede') : 'Son görülme: ' + ago(m.seen_ago)}${m.active_ago != null ? ' · son çalışma: ' + ago(m.active_ago) : ''}</div></div>
      <span class="badge">${ROLE_L[m.role] || m.role}</span></div>
      ${edit ? `<input type="text" data-mname value="${esc(m.name)}" maxlength="40" placeholder="Görünen ad">
      <div class="ctl"><select data-mrole>${['admin', 'editor', 'viewer', 'custom'].filter(r => r !== 'admin' || S.me.role === 'owner').map(r => `<option value="${r}" ${m.role === r ? 'selected' : ''}>${ROLE_L[r]}</option>`).join('')}</select>
      <button class="btn sm danger" data-kick>At</button>
      <div class="perms">${ALL.map(p => `<label class="chk"><input type="checkbox" data-mperm="${p}" ${m.perms.includes(p) ? 'checked' : ''} ${(m.role !== 'custom' || p === 'view') ? 'disabled' : ''}>${PERM_L[p]}</label>`).join('')}</div></div>` : ''}</div>`;
    }).join('')}`;
  $('#dr-close').onclick = closeDrawer;
  const sh = $('#dr-share'); if (sh) sh.onclick = () => shareModal(S.pid);
}
$('#drawer').addEventListener('change', async e => {
  const card = e.target.closest('.mem'); if (!card) return; const u = card.dataset.u; let r;
  if (e.target.matches('[data-mname]')) r = await call('member_set', S.pid, u, e.target.value, null, null);
  else if (e.target.matches('[data-mrole]')) r = await call('member_set', S.pid, u, null, e.target.value, e.target.value === 'custom' ? ['view'] : null);
  else if (e.target.matches('[data-mperm]')) r = await call('member_set', S.pid, u, null, 'custom', $$('[data-mperm]', card).filter(x => x.checked || x.dataset.mperm === 'view').map(x => x.dataset.mperm));
  else return;
  if (r.error) toast(r.error, 'err'); else toast('Güncellendi', 'ok');
  await syncTick(); renderMembers();
});
$('#drawer').addEventListener('click', e => {
  const b = e.target.closest('[data-kick]'); if (!b) return; const card = b.closest('.mem'), m = S.members.find(x => x.uid === card.dataset.u);
  const md = modal(`<h2>${esc(m.name)} projeden atılsın mı?</h2><p class="muted" style="margin-top:6px">Bu kişi projeye erişimini kaybeder. Tekrar paylaşım kodu gerekir.</p><div class="actions"><button class="btn" data-close>Vazgeç</button><button class="btn danger" id="kk">At</button></div>`);
  $('#kk', md.el).onclick = async () => { const r = await call('member_kick', S.pid, m.uid); md.close(); if (r.error) return toast(r.error, 'err'); toast('Üye atıldı', 'ok'); await syncTick(); renderMembers(); };
});
document.addEventListener('mousedown', e => { if ($('#drawer').classList.contains('show') && !e.target.closest('#drawer') && !e.target.closest('.modal-back') && !e.target.closest('#ed-members')) closeDrawer(); });

initVp();
pane('projects');
