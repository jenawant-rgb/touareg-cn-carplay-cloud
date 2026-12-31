const root = document.querySelector("#app");

const S = {
  me: null,
  view: "overview",
  data: {},
  loading: false,
  notice: null,
  selectedVehicle: null,
  packageLink: null,
};

const views = [
  ["overview", "总览", null, "发布、车辆与运行状态"],
  ["accounts", "车主账户", "accounts.read", "创建、禁用与重置车主账户"],
  ["vehicles", "车辆与设备", "vehicles.read", "领取码、车机与安装包"],
  ["releases", "版本与通道", "catalog.read", "签名制品、候选版本与 stable"],
  ["builds", "构建", "builds.read", "可选的自托管 GitHub Runner"],
  ["packages", "安装包", "packages.read", "管理员生成的一次性下载包"],
  ["audit", "操作审计", "audit.read", "管理员敏感操作记录"],
  ["admins", "管理员", "admins.read", "独立后台账户与角色"],
];
const roleLabels = {
  support: "支持",
  release_manager: "发布管理员",
  release_approver: "发布审批",
  super_admin: "超级管理员",
};
const componentLabels = {
  "cloudtouareg-agent": "上传代理",
  "CloudTouaregSense.jar": "采集器",
};
const statusLabels = {
  draft: "草稿",
  published: "已发布",
  yanked: "已撤回",
  pending: "等待领取",
  delivered: "已领取",
  applied: "已安装",
  rejected: "已拒绝",
  failed: "失败",
  expired: "已过期",
  queued: "已排队",
  dispatched: "已派发",
  running: "构建中",
  succeeded: "构建成功",
  failed: "构建失败",
};

const esc = (value) =>
  String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const fmtTime = (value) =>
  value
    ? new Date(value * 1000).toLocaleString("zh-CN", {
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
    : "—";
const fmtSize = (value) => {
  const bytes = Number(value || 0);
  return bytes >= 1024 * 1024
    ? `${(bytes / 1024 / 1024).toFixed(2)} MB`
    : `${Math.max(1, Math.round(bytes / 1024))} KB`;
};
const pill = (text, tone = "") => `<span class="pill ${tone}">${esc(text)}</span>`;
const can = (permission) => !!S.me?.permissions?.includes(permission);

async function api(path, method = "GET", body, options = {}) {
  const init = {
    method,
    cache: "no-store",
    credentials: "same-origin",
    signal: AbortSignal.timeout(60000),
    ...options,
  };
  if (body !== undefined) {
    if (body instanceof Blob) {
      init.body = body;
      init.headers = { "Content-Type": "application/octet-stream", ...(options.headers || {}) };
    } else {
      init.body = JSON.stringify(body);
      init.headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    }
  }
  const response = await fetch(`/api/admin/${path}`, init);
  if (response.status === 401) {
    S.me = null;
    throw new Error("登录已过期，请重新登录");
  }
  let result = null;
  try {
    result = await response.json();
  } catch {
    result = null;
  }
  if (!response.ok) {
    const error = new Error(result?.detail || `请求失败（HTTP ${response.status}）`);
    error.status = response.status;
    throw error;
  }
  return result;
}

function currentView() {
  return views.find((item) => item[0] === S.view) || views[0];
}

function renderLogin() {
  root.innerHTML = `
    <main class="login-shell">
      <section class="login-card">
        <div class="login-mark">云</div>
        <h1>云·途锐管理后台</h1>
        <p>管理员身份与车主登录完全独立。这里不显示车主密码、设备令牌或签名私钥。</p>
        <form id="login-form" class="stack">
          <label class="field"><span>管理员邮箱</span>
            <input name="email" type="email" value="admin@selfhost.local" autocomplete="username" required />
          </label>
          <label class="field"><span>管理员密码</span>
            <input name="password" type="password" autocomplete="current-password" required />
          </label>
          <div class="form-error" id="login-error" role="alert"></div>
          <button class="btn primary" type="submit">登录管理后台</button>
        </form>
        <p class="helper" style="margin-top:18px">
          首次登录使用 <span class="mono">admin@selfhost.local</span> 与部署时配置的
          <span class="mono">ADMIN_KEY</span>。登录后请在“管理员”中创建个人账户与最小权限角色。
        </p>
      </section>
    </main>`;
  const form = root.querySelector("#login-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button");
    const error = root.querySelector("#login-error");
    error.textContent = "";
    button.disabled = true;
    try {
      const values = new FormData(form);
      await api("session", "POST", {
        email: values.get("email"),
        password: values.get("password"),
      });
      const me = await api("me");
      S.me = me.admin;
      S.view = "overview";
      await loadView("overview");
    } catch (failure) {
      error.textContent = failure.message || "登录失败";
    } finally {
      button.disabled = false;
    }
  });
}

function visibleViews() {
  return views.filter((item) => !item[2] || can(item[2]));
}

function renderShell() {
  const header = currentView();
  const navigation = visibleViews()
    .map(
      ([id, label]) =>
        `<button type="button" data-view="${id}" class="${id === S.view ? "active" : ""}">${esc(label)}</button>`,
    )
    .join("");
  root.innerHTML = `
    <div class="layout">
      <aside class="sidebar">
        <div class="brand">
          <div class="brand-badge">云</div>
          <div><strong>途锐管理后台</strong><small>CLOUD OPERATIONS</small></div>
        </div>
        <nav class="nav">${navigation}</nav>
        <div class="sidebar-foot">
          <b>${esc(S.me.email)}</b>
          ${esc(roleLabels[S.me.role] || S.me.role)}
        </div>
      </aside>
      <main class="main">
        <header class="topbar">
          <div><h1>${esc(header[1])}</h1><p>${esc(header[3])}</p></div>
          <div class="top-actions">
            <span class="admin-chip">${esc(roleLabels[S.me.role] || S.me.role)}</span>
            <button type="button" class="btn small" data-action="logout">退出登录</button>
          </div>
        </header>
        <div id="notice-slot"></div>
        <div id="view-root">${renderLoading()}</div>
      </main>
    </div>`;
}

function renderLoading() {
  return `<section class="panel"><div class="empty">正在读取管理数据…</div></section>`;
}

function showNotice(text, tone = "") {
  S.notice = text ? { text, tone } : null;
  const slot = document.querySelector("#notice-slot");
  if (slot) {
    slot.innerHTML = S.notice
      ? `<div class="notice ${esc(tone)}" role="status">${esc(text)}</div>`
      : "";
  }
}

function render() {
  if (!S.me) {
    renderLogin();
    return;
  }
  renderShell();
  showNotice(S.notice?.text, S.notice?.tone);
  const slot = document.querySelector("#view-root");
  if (!slot) return;
  if (S.loading) {
    slot.innerHTML = renderLoading();
    return;
  }
  slot.innerHTML = renderView();
}

function renderView() {
  switch (S.view) {
    case "accounts":
      return renderAccounts();
    case "vehicles":
      return renderVehicles();
    case "releases":
      return renderReleases();
    case "builds":
      return renderBuilds();
    case "packages":
      return renderPackages();
    case "audit":
      return renderAudit();
    case "admins":
      return renderAdmins();
    default:
      return renderOverview();
  }
}

function renderOverview() {
  const stats = S.data.overview?.overview;
  if (!stats) return `<section class="panel"><div class="empty">暂无数据</div></section>`;
  const channels = S.data.channels?.channels || [];
  const rows = channels
    .map(
      (item) =>
        `<tr><td>${pill(item.channel === "stable" ? "stable" : "beta", item.channel === "stable" ? "green" : "amber")}</td>
         <td><b>${esc(item.releaseSet?.version || "—")}</b><small>${esc(item.releaseSet?.title || "")}</small></td>
         <td>${fmtTime(item.updatedAt)}</td></tr>`,
    )
    .join("");
  const warnings = [];
  if (!stats.packageSigningConfigured)
    warnings.push("未配置 OTA_PUBLIC_KEYS，管理员不能接收签名版本，也不能生成安装包。");
  if (!(stats.configuredPublicOrigin || "").startsWith("https://"))
    warnings.push("用于车机的 HTTPS 公共地址未配置；无法生成安装包。");
  if (!stats.packageCaConfigured)
    warnings.push("未指定自定义 CA，安装包将使用仓库内置 CA；自建证书部署必须在 INSTALL_CA_FILE 配置部署 CA。");
  return `
    <section class="cards">
      ${[
        ["车主账户", stats.accounts],
        ["车辆", stats.vehicles],
        ["活跃设备", stats.devices],
        ["进行中的更新", stats.activeCommands],
        ["组件版本", stats.releases],
        ["发布集合", stats.releaseSets],
        ["安装包", stats.packages],
        ["stable", stats.stableVersion || "未发布"],
      ]
        .map(([label, value]) => `<div class="stat"><small>${esc(label)}</small><b>${esc(value)}</b></div>`)
        .join("")}
    </section>
    ${warnings.length ? `<div class="notice">${warnings.map(esc).join(" ")}</div>` : ""}
    <section class="split">
      <div class="panel">
        <div class="panel-head"><div><h2>发布通道</h2><p>车主端只读取 stable；stable 必须先进入 beta 再由发布审批角色批准。</p></div></div>
        <div class="table-wrap"><table>
          <thead><tr><th>通道</th><th>版本</th><th>更新时间</th></tr></thead>
          <tbody>${rows || `<tr><td colspan="3" class="empty">尚未发布任何版本</td></tr>`}</tbody>
        </table></div>
      </div>
      <div class="panel">
        <div class="panel-head"><div><h2>包生成配置</h2><p>签名私钥不会进入本后台。</p></div></div>
        <dl class="kv">
          <dt>车机地址</dt><dd>${esc(stats.configuredPublicOrigin || "未配置")}</dd>
          <dt>OTA 验签</dt><dd>${stats.packageSigningConfigured ? pill("已配置", "green") : pill("未配置", "red")}</dd>
          <dt>自定义 CA</dt><dd>${stats.packageCaConfigured ? pill("部署 CA", "green") : pill("内置 CA", "amber")}</dd>
          <dt>stable 版本</dt><dd>${esc(stats.stableVersion || "未发布")}</dd>
        </dl>
      </div>
    </section>`;
}

function renderAccounts() {
  const accounts = S.data.accounts?.accounts || [];
  const rows = accounts
    .map(
      (account) => `
      <tr>
        <td><b>${esc(account.email)}</b><small class="mono">${esc(account.id)}</small></td>
        <td>${account.active ? pill("正常", "green") : pill("已禁用", "red")}
          ${account.vehicles.map((v) => `<small>${esc(v.vehicleName)} · ${esc(v.role)}</small>`).join("") || `<small>未绑定车辆</small>`}</td>
        <td>${fmtTime(account.createdAt)}</td>
        <td><div class="actions">
          ${can("accounts.write") ? (account.active
            ? `<button class="btn small danger" data-action="account-disable" data-id="${esc(account.id)}">禁用</button>`
            : `<button class="btn small" data-action="account-enable" data-id="${esc(account.id)}">恢复</button>`)
            : ""}
          ${can("accounts.write") ? `<button class="btn small" data-action="account-reset" data-id="${esc(account.id)}">重置密码</button>` : ""}
        </div></td>
      </tr>`,
    )
    .join("");
  return `
    <section class="panel">
      <div class="panel-head"><div><h2>车主账户</h2><p>禁用会立即撤销登录会话与 Face ID 凭据；重置密码会要求所有设备重新登录。</p></div></div>
      <div class="table-wrap"><table>
        <thead><tr><th>账户</th><th>状态与车辆</th><th>创建时间</th><th>操作</th></tr></thead>
        <tbody>${rows || `<tr><td colspan="4" class="empty">没有车主账户</td></tr>`}</tbody>
      </table></div>
    </section>
    ${can("accounts.write") ? `<section class="panel">
      <div class="panel-head"><div><h2>新建车主账户</h2><p>可选同时创建一辆归属该账户的车辆。</p></div></div>
      <form data-form="account-create" class="form-grid">
        <label class="field"><span>邮箱</span><input name="email" type="email" required /></label>
        <label class="field"><span>初始密码（至少 8 位）</span><input name="password" type="password" minlength="8" required /></label>
        <label class="field wide"><span>车辆名称（可选）</span><input name="vehicleName" maxlength="120" /></label>
        <div class="wide actions"><button class="btn primary" type="submit">创建账户</button></div>
      </form>
    </section>` : ""}`;
}

function renderVehicles() {
  const vehicles = S.data.vehicles?.vehicles || [];
  const accounts = S.data.accounts?.accounts || [];
  const list = vehicles
    .map(
      (vehicle) => `
      <div class="row-card ${vehicle.id === S.selectedVehicle ? "active" : ""}">
        <div class="row-card-top"><div>
          <h3>${esc(vehicle.name)}</h3>
          <p>${esc(vehicle.members.map((m) => `${m.email}（${m.role}）`).join("、") || "无成员")}</p>
        </div>${vehicle.deviceCount ? pill(`${vehicle.deviceCount} 台设备`, "green") : pill("暂无设备")}</div>
        <div class="actions">
          <button class="btn small" data-action="vehicle-select" data-id="${esc(vehicle.id)}">查看</button>
        </div>
      </div>`,
    )
    .join("");
  return `
    <section class="split">
      <div>
        <section class="panel">
          <div class="panel-head"><div><h2>车辆</h2><p>选择车辆后查看设备、领取记录并生成安装包。</p></div></div>
          <div class="list">${list || `<div class="empty">还没有车辆</div>`}</div>
        </section>
        ${can("vehicles.write") ? `<section class="panel">
          <div class="panel-head"><div><h2>新建车辆</h2><p>指定一个已有车主账户作为车辆所有者。</p></div></div>
          <form data-form="vehicle-create" class="form-grid">
            <label class="field"><span>车辆名称</span><input name="name" maxlength="120" required /></label>
            <label class="field"><span>车主账户</span><select name="ownerAccountId" required>
              <option value="">选择账户</option>
              ${accounts.filter((a) => a.active).map((a) => `<option value="${esc(a.id)}">${esc(a.email)}</option>`).join("")}
            </select></label>
            <div class="wide actions"><button class="btn primary" type="submit">创建车辆</button></div>
          </form>
        </section>` : ""}
      </div>
      <div>${renderVehicleDetail()}</div>
    </section>`;
}

function renderVehicleDetail() {
  const vehicle = S.data.vehicle?.vehicle;
  if (!S.selectedVehicle) return `<section class="panel"><div class="empty">从左侧选择一辆车查看详情</div></section>`;
  if (!vehicle) return renderLoading();
  const devices = vehicle.devices || [];
  const claims = vehicle.enrollmentCodes || [];
  const packages = vehicle.installPackages || [];
  const link = S.packageLink && S.packageLink.vehicleId === vehicle.id ? S.packageLink : null;
  return `
    <section class="panel">
      <div class="panel-head"><div><h2>${esc(vehicle.name)}</h2><p class="mono">${esc(vehicle.id)}</p></div></div>
      <dl class="kv">
        <dt>时区</dt><dd>${esc(vehicle.timezone)}</dd>
        <dt>成员</dt><dd>${vehicle.members.map((m) => `${esc(m.email)} · ${esc(m.role)}${m.active ? "" : "（已禁用）"}`).join("<br />") || "—"}</dd>
        <dt>最近上报</dt><dd>${fmtTime(vehicle.lastSeenAt)}</dd>
      </dl>
      ${can("packages.write") || can("vehicles.write") ? `<div class="actions section-gap">
        ${can("vehicles.write") ? `<button class="btn small" data-action="short-claim" data-id="${esc(vehicle.id)}">生成 10 分钟领取码</button>` : ""}
        ${can("packages.write") ? `<button class="btn primary small" data-action="package-create" data-id="${esc(vehicle.id)}">生成安装包（72 小时）</button>` : ""}
      </div>` : ""}
      ${link ? `<div class="download-box"><b>一次性下载链接</b>
        <a href="${esc(link.downloadPath)}" download>${esc(link.filename)}</a>
        <small class="sub">${fmtSize(link.size)} · 有效至 ${fmtTime(link.expiresAt)} · 仅可下载一次，离开页面前请保存</small>
      </div>` : ""}
    </section>
    <section class="panel">
      <div class="panel-head"><div><h2>设备</h2><p>令牌只保存在车机，后台只能看到设备状态与上报版本。</p></div></div>
      <div class="list">${devices.map((device) => `
        <div class="row-card">
          <div class="row-card-top"><div><h3>${esc(device.name)}</h3>
            <p>${device.revokedAt ? pill("已撤销", "red") : pill("活跃", "green")} · 最近 ${fmtTime(device.lastSeenAt)}</p></div></div>
          <p>代理 ${esc(device.components?.["cloudtouareg-agent"] || "未上报")} · 采集器 ${esc(device.components?.["CloudTouaregSense.jar"] || "未上报")}</p>
          ${can("vehicles.write") && !device.revokedAt ? `<div class="actions"><button class="btn small danger" data-action="device-revoke" data-vehicle="${esc(vehicle.id)}" data-id="${esc(device.id)}">撤销设备</button></div>` : ""}
        </div>`).join("") || `<div class="empty">还没有车机设备。生成安装包并安装后，设备会出现在这里。</div>`}</div>
    </section>
    <section class="panel">
      <div class="panel-head"><div><h2>最近领取码与安装包</h2><p>领取码明文只在生成时出现；安装包下载链接只返回一次。</p></div></div>
      <div class="table-wrap"><table>
        <thead><tr><th>类型</th><th>时间</th><th>状态</th></tr></thead>
        <tbody>
          ${claims.map((claim) => `<tr><td>领取码</td><td>${fmtTime(claim.createdAt)}<small>有效至 ${fmtTime(claim.expiresAt)}</small></td><td>${claim.consumedAt ? `已领取${claim.consumedName ? " · " + esc(claim.consumedName) : ""}` : claim.expiresAt * 1000 > Date.now() ? "未领取" : "已过期"}</td></tr>`).join("")}
          ${packages.map((item) => `<tr><td>安装包<small class="mono">${esc(item.filename)}</small></td><td>${fmtTime(item.createdAt)}</td><td>${item.downloadedAt ? `已下载 ${fmtTime(item.downloadedAt)}` : item.expiresAt * 1000 > Date.now() ? "未下载" : "已过期"}<small>${fmtSize(item.size)}</small></td></tr>`).join("")}
        </tbody>
      </table></div>
    </section>`;
}

function renderReleases() {
  const releases = S.data.releases?.releases || [];
  const sets = S.data.releaseSets?.releaseSets || [];
  const firmwareRows = releases
    .map(
      (item) => `<tr>
        <td>${esc(componentLabels[item.component] || item.component)}</td>
        <td><b>${esc(item.version)}</b></td>
        <td>${fmtSize(item.size)}</td>
        <td class="mono">${esc(item.sha256.slice(0, 16))}…</td>
        <td>${fmtTime(item.createdAt)}</td>
      </tr>`,
    )
    .join("");
  const agentOptions = releases
    .filter((item) => item.component === "cloudtouareg-agent")
    .map((item) => `<option value="${esc(item.id)}">${esc(item.version)}</option>`)
    .join("");
  const collectorOptions = releases
    .filter((item) => item.component === "CloudTouaregSense.jar")
    .map((item) => `<option value="${esc(item.id)}">${esc(item.version)}</option>`)
    .join("");
  const setsHtml = sets
    .map((item) => {
      const channels = item.channels || [];
      const actions = [];
      if (can("catalog.publish.beta") && !channels.includes("beta") && item.status !== "yanked")
        actions.push(`<button class="btn small" data-action="release-publish" data-id="${esc(item.id)}" data-channel="beta">发布 beta</button>`);
      if (can("catalog.publish.stable") && !channels.includes("stable") && item.status === "published")
        actions.push(`<button class="btn small primary" data-action="release-publish" data-id="${esc(item.id)}" data-channel="stable">批准 stable</button>`);
      if (can("catalog.yank") && item.status !== "yanked")
        actions.push(`<button class="btn small danger" data-action="release-yank" data-id="${esc(item.id)}">撤回</button>`);
      return `<div class="row-card">
        <div class="row-card-top"><div><h3>${esc(item.version)} ${item.title ? "· " + esc(item.title) : ""}</h3>
          <p>${item.components.map((c) => `${esc(componentLabels[c.component] || c.component)} ${esc(c.version)}`).join(" · ")}</p></div>
          <div>${pill(statusLabels[item.status] || item.status, item.status === "published" ? "green" : item.status === "yanked" ? "red" : "")}
            ${channels.map((channel) => pill(channel, channel === "stable" ? "green" : "amber")).join("")}</div></div>
        ${item.notes ? `<p>${esc(item.notes)}</p>` : ""}
        <p>创建 ${fmtTime(item.createdAt)}${item.publishedAt ? " · 发布 " + fmtTime(item.publishedAt) : ""}</p>
        ${actions.length ? `<div class="actions">${actions.join("")}</div>` : ""}
      </div>`;
    })
    .join("");
  return `
    ${can("catalog.write") ? `<section class="panel">
      <div class="panel-head"><div><h2>导入已签名组件</h2><p>只接受已用配置公钥验证过的官方 OTA tar，不能上传普通二进制。</p></div></div>
      <form data-form="firmware-upload" class="form-grid">
        <label class="field"><span>组件</span><select name="component" required>
          <option value="cloudtouareg-agent">${esc(componentLabels["cloudtouareg-agent"])}（cloudtouareg-agent）</option>
          <option value="CloudTouaregSense.jar">${esc(componentLabels["CloudTouaregSense.jar"])}（CloudTouaregSense.jar）</option>
        </select></label>
        <label class="field"><span>版本（由签名 manifest 固定）</span><input name="version" placeholder="例如 0.2.0" pattern="\\d+(\\.\\d+){1,3}" required /></label>
        <label class="field wide"><span>签名 OTA tar</span><input name="package" type="file" accept=".tar,application/x-tar" required /></label>
        <div class="wide actions"><button class="btn primary" type="submit">验证签名并导入</button></div>
      </form>
    </section>` : ""}
    <section class="panel">
          <div class="panel-head"><div><h2>发布集合</h2><p>一个版本包含上传代理与采集器两个已签名组件；已发布版本不可覆盖。</p></div></div>
          <div class="list">${setsHtml || `<div class="empty">还没有发布集合</div>`}</div>
    </section>
        ${can("catalog.write") ? `<section class="panel">
          <div class="panel-head"><div><h2>创建发布集合</h2><p>先创建草稿，再发布到 beta；stable 需要发布审批角色。</p></div></div>
          <form data-form="release-create" class="form-grid">
            <label class="field"><span>版本</span><input name="version" placeholder="例如 2027.01.1" pattern="\\d+(\\.\\d+){1,3}" required /></label>
            <label class="field"><span>标题</span><input name="title" maxlength="200" /></label>
            <label class="field"><span>上传代理版本</span><select name="agentReleaseId" required><option value="">选择</option>${agentOptions}</select></label>
            <label class="field"><span>采集器版本</span><select name="collectorReleaseId" required><option value="">选择</option>${collectorOptions}</select></label>
            <label class="field wide"><span>更新说明</span><textarea name="notes" maxlength="2000"></textarea></label>
            <div class="wide actions"><button class="btn primary" type="submit" ${!agentOptions || !collectorOptions ? "disabled" : ""}>创建草稿</button></div>
          </form>
        </section>` : ""}
    <section class="panel">
        <div class="panel-head"><div><h2>已签名组件</h2><p>最新在前；安装包只从这些制品组装。</p></div></div>
        <div class="table-wrap"><table>
          <thead><tr><th>组件</th><th>版本</th><th>大小</th><th>SHA-256</th><th>导入时间</th></tr></thead>
          <tbody>${firmwareRows || `<tr><td colspan="5" class="empty">还没有签名组件</td></tr>`}</tbody>
        </table></div>
    </section>`;
}

function renderBuilds() {
  const builds = S.data.builds?.builds || [];
  const configuration = S.data.builds?.configuration || {};
  const rows = builds
    .map(
      (item) => `<div class="row-card">
        <div class="row-card-top"><div>
          <h3>${esc(item.version || "未指定版本")} ${item.title ? "· " + esc(item.title) : ""}</h3>
          <p>${esc(item.sourceRef)} → <span class="mono">${esc(item.sourceSha ? item.sourceSha.slice(0, 12) + "…" : "等待解析")}</span></p>
        </div>
        <div>${pill(statusLabels[item.status] || item.status, item.status === "succeeded" ? "green" : item.status === "failed" ? "red" : "amber")}</div></div>
        ${item.artifacts?.length ? `<p>${item.artifacts.map((artifact) => `${esc(componentLabels[artifact.component] || artifact.component)} ${esc(artifact.version)} · ${esc(artifact.sha256.slice(0, 12))}…`).join("<br />")}</p>` : ""}
        ${item.error ? `<p style="color:#9d2f2f">${esc(item.error)}</p>` : ""}
        <p>请求 ${fmtTime(item.createdAt)} · 构建 ${fmtTime(item.startedAt)} · 完成 ${fmtTime(item.finishedAt)}</p>
      </div>`,
    )
    .join("");
  return `
    <section class="panel">
      <div class="panel-head"><div><h2>构建 Runner 配置</h2><p>自托管 Runner 是可选能力；未配置时仍可由管理员导入已签名官方制品并生成安装包。</p></div></div>
      <dl class="kv">
        <dt>GitHub 仓库</dt><dd>${esc(configuration.repository || "未配置 GITHUB_REPOSITORY")}</dd>
        <dt>工作流</dt><dd>${esc(configuration.workflow || "—")} <span class="mono">@ ${esc(configuration.workflowRef || "—")}</span></dd>
        <dt>状态</dt><dd>${configuration.ready ? pill("可派发", "green") : pill("未配置或回调令牌缺失", "amber")}</dd>
      </dl>
      ${can("builds.write") ? `<form data-form="build-create" class="form-grid section-gap">
        <label class="field"><span>GitHub 分支、tag 或 ref</span><input name="sourceRef" value="main" maxlength="160" required /></label>
        <label class="field"><span>组件版本</span><input name="version" placeholder="例如 0.3.0" pattern="\\d+(\\.\\d+){1,3}" required /></label>
        <label class="field wide"><span>版本标题</span><input name="title" maxlength="200" /></label>
        <div class="wide actions"><button class="btn primary" type="submit" ${configuration.ready ? "" : "disabled"}>固定 commit SHA 并派发构建</button></div>
      </form>
      <p class="helper section-gap">服务端先把 ref 解析为完整 commit SHA，再派发工作流。构建成功后，两个已签名组件会进入“版本与通道”，需要管理员另行创建发布集合并走 beta → stable。</p>` : ""}
    </section>
    <section class="panel">
      <div class="panel-head"><div><h2>构建任务</h2><p>Runner 构建、QNX/J9 检查、独立签名和回调发布的状态。</p></div></div>
      <div class="list">${rows || `<div class="empty">还没有构建任务</div>`}</div>
    </section>`;
}

function renderPackages() {
  const packages = S.data.packages?.packages || [];
  const rows = packages
    .map(
      (item) => `<tr>
        <td><b>${esc(item.vehicleName)}</b><small class="mono">${esc(item.filename)}</small></td>
        <td>${esc(item.releaseVersion)}</td>
        <td>${fmtSize(item.size)}<small class="mono">${esc(item.sha256.slice(0, 16))}…</small></td>
        <td>${fmtTime(item.createdAt)}<small>有效至 ${fmtTime(item.expiresAt)}</small></td>
        <td>${item.downloadedAt ? "已下载 " + fmtTime(item.downloadedAt) : item.expiresAt * 1000 > Date.now() ? pill("未下载", "green") : pill("已过期", "red")}</td>
      </tr>`,
    )
    .join("");
  return `<section class="panel">
    <div class="panel-head"><div><h2>安装包记录</h2><p>下载链接只保存哈希，无法从列表重新获取。下载链接一次性使用。</p></div></div>
    <div class="table-wrap"><table>
      <thead><tr><th>车辆与文件</th><th>版本</th><th>大小与校验</th><th>创建时间</th><th>下载状态</th></tr></thead>
      <tbody>${rows || `<tr><td colspan="5" class="empty">还没有安装包，请到“车辆与设备”中生成</td></tr>`}</tbody>
    </table></div>
  </section>`;
}

function renderAudit() {
  const events = S.data.audit?.events || [];
  const rows = events
    .map(
      (item) => `<tr>
        <td>${fmtTime(item.createdAt)}</td>
        <td><b>${esc(item.adminEmail || item.adminId || "系统")}</b></td>
        <td>${esc(item.action)}<small>${esc(item.targetType || "")} ${esc(item.targetId || "")}</small></td>
        <td>${esc(item.detail || "—")}</td>
      </tr>`,
    )
    .join("");
  return `<section class="panel">
    <div class="panel-head"><div><h2>操作审计</h2><p>记录管理员登录、账户、设备、发布与安装包操作；不记录密码和令牌。</p></div></div>
    <div class="table-wrap"><table>
      <thead><tr><th>时间</th><th>管理员</th><th>动作</th><th>详情</th></tr></thead>
      <tbody>${rows || `<tr><td colspan="4" class="empty">暂无审计事件</td></tr>`}</tbody>
    </table></div>
  </section>`;
}

function renderAdmins() {
  const admins = S.data.admins?.admins || [];
  const rows = admins
    .map(
      (item) => `<tr>
        <td><b>${esc(item.email)}</b><small class="mono">${esc(item.id)}</small></td>
        <td>${esc(roleLabels[item.role] || item.role)}</td>
        <td>${item.active ? pill("正常", "green") : pill("已禁用", "red")}</td>
        <td>${fmtTime(item.lastLoginAt)}</td>
        <td>${can("admins.write") && item.id !== S.me.id && item.active ? `<button class="btn small danger" data-action="admin-disable" data-id="${esc(item.id)}">禁用</button>` : ""}</td>
      </tr>`,
    )
    .join("");
  return `
    <section class="panel">
      <div class="panel-head"><div><h2>管理员账户</h2><p>管理员与车主完全隔离；按角色最小权限授予。</p></div></div>
      <div class="table-wrap"><table>
        <thead><tr><th>管理员</th><th>角色</th><th>状态</th><th>最近登录</th><th>操作</th></tr></thead>
        <tbody>${rows}</tbody>
      </table></div>
    </section>
    <section class="panel">
      <div class="panel-head"><div><h2>邀请管理员</h2><p>支持：账户/车辆；发布管理员：导入与 beta；发布审批：stable 与撤回；超级管理员：全部。</p></div></div>
      <form data-form="admin-create" class="form-grid">
        <label class="field"><span>邮箱</span><input name="email" type="email" required /></label>
        <label class="field"><span>初始密码（至少 12 位）</span><input name="password" type="password" minlength="12" required /></label>
        <label class="field"><span>角色</span><select name="role" required>
          ${Object.entries(roleLabels).map(([value, label]) => `<option value="${value}">${esc(label)}</option>`).join("")}
        </select></label>
        <div class="actions" style="align-self:end"><button class="btn primary" type="submit">创建管理员</button></div>
      </form>
    </section>`;
}

async function loadView(view = S.view, { keepNotice = false } = {}) {
  if (!keepNotice) showNotice("");
  S.view = view;
  S.loading = true;
  render();
  try {
    if (view === "overview") {
      const [overview, channels] = await Promise.all([api("overview"), api("channels")]);
      S.data = { overview, channels };
    } else if (view === "accounts") {
      S.data = { accounts: await api(`accounts?query=${encodeURIComponent(S.data.accountQuery || "")}`) };
    } else if (view === "vehicles") {
      const [vehicles, accounts] = await Promise.all([api("vehicles"), api("accounts")]);
      S.data = { vehicles, accounts };
      if (S.selectedVehicle) {
        try {
          S.data.vehicle = await api(`vehicles/${S.selectedVehicle}`);
        } catch {
          S.selectedVehicle = null;
          delete S.data.vehicle;
        }
      }
    } else if (view === "releases") {
      const [releases, releaseSets] = await Promise.all([api("firmware-releases"), api("release-sets")]);
      S.data = { releases, releaseSets };
    } else if (view === "builds") {
      S.data = { builds: await api("builds") };
    } else if (view === "packages") {
      S.data = { packages: await api("install-packages") };
    } else if (view === "audit") {
      S.data = { audit: await api("audit?limit=150") };
    } else if (view === "admins") {
      S.data = { admins: await api("admins") };
    }
  } catch (failure) {
    S.loading = false;
    if (!S.me) {
      render();
      return;
    }
    render();
    showNotice(failure.message, "error");
    return;
  }
  S.loading = false;
  render();
}

async function perform(action, button) {
  const id = button?.dataset?.id || "";
  const vehicleId = button?.dataset?.vehicle || S.selectedVehicle || "";
  try {
    if (action === "account-disable") {
      if (!confirm("禁用该车主账户？其登录会话和 Face ID 会立即失效。")) return;
      await api(`accounts/${id}/disable`, "POST");
      showNotice("车主账户已禁用。", "good");
      await loadView("accounts", { keepNotice: true });
    } else if (action === "account-enable") {
      await api(`accounts/${id}/enable`, "POST");
      showNotice("车主账户已恢复。", "good");
      await loadView("accounts", { keepNotice: true });
    } else if (action === "account-reset") {
      const password = prompt("输入新的车主密码（至少 8 位）。现有登录会话会失效：");
      if (!password) return;
      if (password.length < 8) {
        showNotice("新密码至少 8 位。", "error");
        return;
      }
      await api(`accounts/${id}/reset-password`, "POST", { password });
      showNotice("密码已重置，该账户的现有登录会话已撤销。", "good");
      await loadView("accounts", { keepNotice: true });
    } else if (action === "short-claim") {
      if (!confirm("生成一个 10 分钟有效、仅可使用一次的补装设备领取码？")) return;
      const result = await api(`vehicles/${id}/enrollment-codes`, "POST");
      showNotice(`一次性领取码：${result.code}（有效至 ${fmtTime(result.expiresAt)}）。关闭提示后不再显示。`, "good");
      await loadView("vehicles", { keepNotice: true });
    } else if (action === "device-revoke") {
      if (!confirm("撤销该设备？车机令牌立即失效，进行中的更新会过期。")) return;
      await api(`vehicles/${vehicleId}/devices/${id}/revoke`, "POST");
      showNotice("设备已撤销。", "good");
      await loadView("vehicles", { keepNotice: true });
    } else if (action === "package-create") {
      if (!confirm("按 stable 通道生成该车安装包？将创建一个默认 72 小时有效的一次性安装码。")) return;
      const result = await api(`vehicles/${id}/install-packages`, "POST", { expiresHours: 72 });
      S.packageLink = { ...result.package, vehicleId: id };
      showNotice("安装包已生成。请立即通过右侧的一次性链接下载；链接只能使用一次。", "good");
      await loadView("vehicles", { keepNotice: true });
    } else if (action === "release-publish") {
      const channel = button.dataset.channel;
      if (!confirm(`确认把该版本发布到 ${channel} 通道？`)) return;
      await api(`release-sets/${id}/publish`, "POST", { channel });
      showNotice(`${channel} 通道已更新。`, "good");
      await loadView("releases", { keepNotice: true });
    } else if (action === "release-yank") {
      if (!confirm("撤回该版本？stable/beta 引用、未下载安装包和未完成更新指令都会失效，且不可恢复。")) return;
      await api(`release-sets/${id}/yank`, "POST");
      showNotice("版本已撤回，关联的安装包与未完成指令已失效。", "good");
      S.packageLink = null;
      await loadView("releases", { keepNotice: true });
    } else if (action === "admin-disable") {
      if (!confirm("禁用该管理员并撤销其全部后台会话？")) return;
      await api(`admins/${id}/disable`, "POST");
      showNotice("管理员已禁用。", "good");
      await loadView("admins", { keepNotice: true });
    }
  } catch (failure) {
    showNotice(failure.message, "error");
    if (!S.me) render();
  }
}

document.addEventListener("click", (event) => {
  const target = event.target.closest("button[data-view], button[data-action]");
  if (!target) return;
  if (target.dataset.view) {
    S.notice = null;
    if (target.dataset.view !== "vehicles") S.packageLink = null;
    loadView(target.dataset.view);
    return;
  }
  if (target.dataset.action === "logout") {
    api("session", "DELETE")
      .catch(() => {})
      .finally(() => {
        S.me = null;
        S.notice = null;
        render();
      });
    return;
  }
  if (target.dataset.action === "vehicle-select") {
    S.selectedVehicle = target.dataset.id;
    S.packageLink = null;
    loadView("vehicles");
    return;
  }
  target.disabled = true;
  perform(target.dataset.action, target).finally(() => {
    if (target.isConnected) target.disabled = false;
  });
});

document.addEventListener("submit", async (event) => {
  const form = event.target.closest("form[data-form]");
  if (!form) return;
  event.preventDefault();
  const action = form.dataset.form;
  const button = form.querySelector('button[type="submit"]');
  if (button) button.disabled = true;
  try {
    const values = new FormData(form);
    if (action === "account-create") {
      await api("accounts", "POST", {
        email: values.get("email"),
        password: values.get("password"),
        vehicle_name: values.get("vehicleName") || "",
      });
      showNotice("车主账户已创建。", "good");
      await loadView("accounts", { keepNotice: true });
    } else if (action === "vehicle-create") {
      await api("vehicles", "POST", {
        name: values.get("name"),
        ownerAccountId: values.get("ownerAccountId"),
        timezone: "Asia/Shanghai",
      });
      showNotice("车辆已创建。", "good");
      await loadView("vehicles", { keepNotice: true });
    } else if (action === "firmware-upload") {
      const file = values.get("package");
      if (!(file instanceof File) || !file.size) throw new Error("请选择签名 OTA tar 文件");
      const params = new URLSearchParams({
        component: values.get("component"),
        version: values.get("version"),
      });
      await api(`firmware-releases?${params}`, "POST", file, {
        headers: { "Content-Type": "application/octet-stream" },
      });
      showNotice("签名验证通过，组件已导入。", "good");
      await loadView("releases", { keepNotice: true });
    } else if (action === "release-create") {
      await api("release-sets", "POST", {
        version: values.get("version"),
        title: values.get("title") || "",
        notes: values.get("notes") || "",
        components: {
          "cloudtouareg-agent": values.get("agentReleaseId"),
          "CloudTouaregSense.jar": values.get("collectorReleaseId"),
        },
      });
      showNotice("发布集合草稿已创建。", "good");
      await loadView("releases", { keepNotice: true });
    } else if (action === "build-create") {
      const result = await api("builds", "POST", {
        sourceRef: values.get("sourceRef"),
        version: values.get("version"),
        title: values.get("title") || "",
      });
      showNotice(
        `构建已派发，commit ${result.build?.sourceSha || ""}。Runner 完成后可回到“版本与通道”创建发布集合。`,
        "good",
      );
      await loadView("builds", { keepNotice: true });
    } else if (action === "admin-create") {
      await api("admins", "POST", {
        email: values.get("email"),
        password: values.get("password"),
        role: values.get("role"),
      });
      showNotice("管理员已创建。", "good");
      await loadView("admins", { keepNotice: true });
    }
  } catch (failure) {
    showNotice(failure.message, "error");
  } finally {
    if (button?.isConnected) button.disabled = false;
  }
});

async function boot() {
  try {
    const me = await api("me");
    S.me = me.admin;
    S.view = "overview";
    await loadView("overview");
  } catch {
    S.me = null;
    render();
  }
}

boot();
