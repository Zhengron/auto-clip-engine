from __future__ import annotations

import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from core.models import TaskRecord, new_id
from core.sop import learn_skill
from core.store import JsonStore
from employees import clip_editor
from employees.registry import EmployeeRegistry


BASE_DIR = Path(__file__).resolve().parent
STORE = JsonStore(BASE_DIR / "data")
REGISTRY = EmployeeRegistry()
REGISTRY.register(clip_editor.employee_definition(), clip_editor.run)

ROLES = [
    {
        "id": "employee",
        "name": "员工",
        "summary": "只看到本岗位工作台，提交素材、要求和脚本文案，不暴露 Skill、Agent 等后台概念。",
        "can_manage_skills": False,
        "can_manage_employees": False,
    },
    {
        "id": "supervisor",
        "name": "主管",
        "summary": "查看任务质量、岗位规范沉淀和可复用能力，维护本岗位交付标准。",
        "can_manage_skills": True,
        "can_manage_employees": False,
    },
    {
        "id": "owner",
        "name": "老板",
        "summary": "查看所有岗位、能力资产和交付记录，为后续新增数字员工做决策。",
        "can_manage_skills": True,
        "can_manage_employees": True,
    },
]


def json_response(handler: BaseHTTPRequestHandler, payload, status=200):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def text_response(handler: BaseHTTPRequestHandler, text, status=200, content_type="text/html; charset=utf-8"):
    data = text.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def read_body(handler: BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length", "0") or 0)
    if not length:
        return {}
    raw = handler.rfile.read(length).decode("utf-8")
    return json.loads(raw or "{}")


def create_task(payload: dict) -> dict:
    employee_id = payload.get("employee_id") or "clip_editor"
    employee = REGISTRY.get(employee_id)
    if not employee:
        raise ValueError(f"Unknown employee: {employee_id}")

    task = TaskRecord(
        id=new_id("task"),
        employee_id=employee_id,
        title=payload.get("title") or f"{employee.name}任务",
        params=payload.get("params") or {},
        material_paths=payload.get("material_paths") or [],
        skill_id=payload.get("skill_id") or None,
    )
    return STORE.insert("tasks", task.to_dict())


def start_task(task_id: str) -> dict:
    task = STORE.get("tasks", task_id)
    if not task:
        raise ValueError("Task not found")
    if task.get("status") == "running":
        raise ValueError("Task is already running")

    handler = REGISTRY.handler(task["employee_id"])
    queued = STORE.update("tasks", task_id, {"status": "queued", "current_step": "已加入执行队列"})

    def update(changes: dict):
        STORE.update("tasks", task_id, changes)

    def log(text: str):
        STORE.append_log(task_id, text)

    thread = threading.Thread(target=handler, args=(task, update, log), daemon=True)
    thread.start()
    return queued


def create_clip_editor_job(payload: dict) -> dict:
    title = payload.get("project_name") or "剪辑岗位任务"
    standard_process = payload.get("standard_process") or ""
    operation_requirements = payload.get("operation_requirements") or ""
    source_text = "\n".join(
        part for part in [
            "标准流程：",
            standard_process,
            "操作要求：",
            operation_requirements,
            "字体偏好：" + (payload.get("font_preference") or ""),
            "脚本文案：",
            payload.get("script_copy") or "",
        ] if part.strip()
    )
    skill = learn_skill(
        employee_id="clip_editor",
        name=f"{title} 岗位规范",
        source_text=source_text,
        source_type="clip_editor_form",
    )
    stored_skill = STORE.insert("skills", skill.to_dict())

    material_paths = []
    for key in [
        "template_materials",
        "reference_samples",
        "brand_logo_path",
        "bgm_path",
        "raw_video_materials",
        "mounted_material_path",
    ]:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            material_paths.append(value.strip())

    params = {
        "step": payload.get("step") or "assemble",
        "count": max(1, min(int(payload.get("count") or 1), 99)),
        "template_type": normalize_template_type(payload.get("template_type")),
        "clip_inputs": payload,
    }

    task = create_task({
        "employee_id": "clip_editor",
        "title": title,
        "skill_id": stored_skill["id"],
        "material_paths": material_paths,
        "params": params,
    })
    if payload.get("autostart", True):
        return start_task(task["id"])
    return task


def normalize_template_type(value):
    if value in (1, "1"):
        return 1
    if value in (2, "2"):
        return 2
    return None


INDEX_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>剪辑岗位工作台</title>
  <style>
    :root {
      --bg: #f4f6f8;
      --surface: #ffffff;
      --text: #172033;
      --muted: #667085;
      --line: #d7dde7;
      --primary: #1264a3;
      --primary-dark: #0b4d7d;
      --ok: #138a4b;
      --warn: #b54708;
      --danger: #c0332b;
      --soft: #eef4f8;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
      letter-spacing: 0;
    }
    header {
      height: 64px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 0 24px;
      background: var(--surface);
      border-bottom: 1px solid var(--line);
    }
    h1 { margin: 0; font-size: 20px; }
    h2 { margin: 0 0 14px; font-size: 16px; }
    h3 { margin: 0 0 8px; font-size: 14px; }
    label { display: block; margin: 12px 0 6px; font-size: 13px; font-weight: 700; }
    input, select, textarea {
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 9px 10px;
      font: inherit;
      color: var(--text);
      background: #fff;
    }
    textarea { min-height: 88px; resize: vertical; line-height: 1.55; }
    button {
      height: 38px;
      border: 0;
      border-radius: 6px;
      padding: 0 13px;
      background: var(--primary);
      color: white;
      font: inherit;
      font-weight: 700;
      cursor: pointer;
    }
    button:hover { background: var(--primary-dark); }
    button.secondary {
      background: #f2f4f7;
      color: var(--text);
      border: 1px solid var(--line);
    }
    main { max-width: 1600px; margin: 0 auto; padding: 16px; }
    .sub { margin-top: 4px; color: var(--muted); font-size: 13px; }
    .rolebar { display: flex; align-items: center; gap: 10px; }
    .rolebar select { width: 150px; height: 36px; padding: 0 8px; }
    .grid-2 {
      display: grid;
      grid-template-columns: minmax(520px, 1fr) 410px;
      gap: 16px;
    }
    .grid-3 {
      display: grid;
      grid-template-columns: 320px minmax(420px, 1fr) 420px;
      gap: 16px;
    }
    section, aside, .panel {
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
      min-width: 0;
    }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    .actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 14px; }
    .stack { display: grid; gap: 12px; }
    .card {
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px;
      background: #fbfcfd;
    }
    .task { cursor: pointer; }
    .task.active { outline: 2px solid #9cc7e3; }
    .title-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
    .badge {
      display: inline-flex;
      align-items: center;
      min-height: 24px;
      padding: 0 8px;
      border-radius: 999px;
      background: var(--soft);
      color: var(--primary);
      font-size: 12px;
      font-weight: 800;
      white-space: nowrap;
    }
    .hint { color: var(--muted); font-size: 12px; line-height: 1.55; }
    .status { font-size: 12px; font-weight: 800; color: var(--muted); }
    .status.completed { color: var(--ok); }
    .status.failed { color: var(--danger); }
    .status.running, .status.queued { color: var(--warn); }
    progress { width: 100%; height: 12px; accent-color: var(--primary); }
    .log {
      height: 260px;
      overflow: auto;
      background: #111827;
      color: #dce7f7;
      border-radius: 8px;
      padding: 12px;
      font: 12px/1.55 Consolas, "Courier New", monospace;
      white-space: pre-wrap;
    }
    .asset-list {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }
    .asset {
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 10px;
      background: #fbfcfd;
    }
    .asset label { margin-top: 0; }
    .role-only { display: none; }
    .show { display: block; }
    .show-grid-2 { display: grid; }
    .show-grid-3 { display: grid; }
    a { color: var(--primary); font-weight: 700; text-decoration: none; overflow-wrap: anywhere; }
    @media (max-width: 1100px) {
      .grid-2, .grid-3, .asset-list, .row { grid-template-columns: 1fr; }
      header { height: auto; align-items: flex-start; gap: 12px; padding: 14px 16px; flex-direction: column; }
    }
  </style>
</head>
<body>
  <header>
    <div>
      <h1 id="pageTitle">剪辑岗位工作台</h1>
      <div id="pageSub" class="sub">提交素材、标准流程、操作要求和脚本文案，系统自动生成短视频任务。</div>
    </div>
    <div class="rolebar">
      <span class="hint">当前角色</span>
      <select id="roleSelect">
        <option value="employee">员工</option>
        <option value="supervisor">主管</option>
        <option value="owner">老板</option>
      </select>
    </div>
  </header>

  <main>
    <div id="employeeView" class="role-only grid-2">
      <section>
        <h2>提交剪辑任务</h2>
        <div class="row">
          <div>
            <label>项目 / 客户名称</label>
            <input id="projectName" value="短视频批量剪辑">
          </div>
          <div>
            <label>挂载素材目录</label>
            <input id="mountedMaterialPath" value="D:\Codex\material">
          </div>
        </div>

        <div class="asset-list" style="margin-top:12px;">
          <div class="asset">
            <label>标准流程</label>
            <textarea id="standardProcess" placeholder="例：先按样片节奏拆分镜头，再做隐私打码，最后按模板批量生成。"></textarea>
          </div>
          <div class="asset">
            <label>操作要求</label>
            <textarea id="operationRequirements" placeholder="例：客户出镜必须打码；口播字幕不要遮挡主体；片尾保留转化话术。"></textarea>
          </div>
          <div class="asset">
            <label>参考样片</label>
            <input id="referenceSamples" placeholder="填写样片路径，可多条用换行或分号分隔">
            <input id="referenceSampleFiles" type="file" multiple style="margin-top:8px;">
          </div>
          <div class="asset">
            <label>品牌 Logo 图</label>
            <input id="brandLogoPath" placeholder="Logo 文件路径">
            <input id="brandLogoFile" type="file" accept=".png,.jpg,.jpeg,.webp" style="margin-top:8px;">
          </div>
          <div class="asset">
            <label>字体偏好</label>
            <input id="fontPreference" placeholder="例：微软雅黑加粗，白字黑底，标题偏大">
          </div>
          <div class="asset">
            <label>BGM 背景音乐</label>
            <input id="bgmPath" placeholder="BGM 文件路径">
            <input id="bgmFile" type="file" accept=".mp3,.wav,.aac,.m4a" style="margin-top:8px;">
          </div>
          <div class="asset">
            <label>脚本文案</label>
            <textarea id="scriptCopy" placeholder="粘贴口播、字幕或成片文案。"></textarea>
          </div>
          <div class="asset">
            <label>原始视频素材</label>
            <textarea id="rawVideoMaterials" placeholder="填写原始视频素材目录或文件路径。"></textarea>
          </div>
          <div class="asset">
            <label>模板素材</label>
            <textarea id="templateMaterials" placeholder="填写固定片头、片尾、贴片、模版工程等路径。"></textarea>
          </div>
        </div>

        <div class="row" style="margin-top:12px;">
          <div>
            <label>执行方式</label>
            <select id="step">
              <option value="assemble" selected>只生成成片</option>
              <option value="full">完整流程：预处理 + 打码 + 生成</option>
              <option value="preprocess">只预处理素材</option>
              <option value="blur">只做隐私打码</option>
            </select>
          </div>
          <div>
            <label>剪辑模板</label>
            <select id="templateType">
              <option value="">全部模板</option>
              <option value="1">Type 1 快节奏展示</option>
              <option value="2">Type 2 信任建立</option>
            </select>
          </div>
        </div>
        <div class="row">
          <div>
            <label>生成数量</label>
            <input id="count" type="number" min="1" max="99" value="3">
          </div>
          <div>
            <label>任务备注</label>
            <input id="taskNote" placeholder="例：先出 3 条测试版给主管复核">
          </div>
        </div>
        <div class="actions">
          <button onclick="submitClipJob(true)">提交并开始</button>
          <button class="secondary" onclick="submitClipJob(false)">只登记任务</button>
          <button class="secondary" onclick="refresh()">刷新</button>
        </div>
        <p class="hint">员工侧只处理岗位交付需要的内容。后台会自动把标准流程和操作要求沉淀为岗位规范，只有主管和老板可见。</p>
      </section>

      <aside>
        <h2>我的任务</h2>
        <div id="employeeTasks" class="stack"></div>
        <div id="employeeTaskDetail" style="margin-top:14px;"></div>
      </aside>
    </div>

    <div id="managerView" class="role-only grid-3">
      <aside>
        <h2>角色管理</h2>
        <div id="roles" class="stack"></div>
        <h2 style="margin-top:18px;">岗位员工</h2>
        <div id="employees" class="stack"></div>
      </aside>
      <section>
        <h2>岗位能力沉淀</h2>
        <div id="skills" class="stack"></div>
      </section>
      <aside>
        <h2>任务看板</h2>
        <div id="managerTasks" class="stack"></div>
        <div id="managerTaskDetail" style="margin-top:14px;"></div>
      </aside>
    </div>
  </main>

  <script>
    let currentRole = localStorage.getItem("dep_role") || "employee";
    let selectedTask = null;

    async function api(path, options = {}) {
      const res = await fetch(path, {
        headers: { "Content-Type": "application/json" },
        ...options
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "请求失败");
      return data;
    }

    function applyRole() {
      localStorage.setItem("dep_role", currentRole);
      document.getElementById("roleSelect").value = currentRole;
      const employeeView = document.getElementById("employeeView");
      const managerView = document.getElementById("managerView");
      employeeView.className = "role-only grid-2" + (currentRole === "employee" ? " show-grid-2" : "");
      managerView.className = "role-only grid-3" + (currentRole !== "employee" ? " show-grid-3" : "");
      document.getElementById("pageTitle").textContent = currentRole === "employee" ? "剪辑岗位工作台" : "岗位管理后台";
      document.getElementById("pageSub").textContent = currentRole === "employee"
        ? "提交素材、标准流程、操作要求和脚本文案，系统自动生成短视频任务。"
        : "查看岗位能力沉淀、角色权限、任务执行和产物记录。";
    }

    function fileNames(id) {
      const input = document.getElementById(id);
      if (!input || !input.files || !input.files.length) return [];
      return Array.from(input.files).map(file => file.name);
    }

    function gatherClipForm(autostart) {
      return {
        autostart,
        project_name: document.getElementById("projectName").value.trim(),
        mounted_material_path: document.getElementById("mountedMaterialPath").value.trim(),
        standard_process: document.getElementById("standardProcess").value.trim(),
        operation_requirements: document.getElementById("operationRequirements").value.trim(),
        reference_samples: document.getElementById("referenceSamples").value.trim() || fileNames("referenceSampleFiles").join("; "),
        brand_logo_path: document.getElementById("brandLogoPath").value.trim() || fileNames("brandLogoFile").join("; "),
        font_preference: document.getElementById("fontPreference").value.trim(),
        bgm_path: document.getElementById("bgmPath").value.trim() || fileNames("bgmFile").join("; "),
        script_copy: document.getElementById("scriptCopy").value.trim(),
        raw_video_materials: document.getElementById("rawVideoMaterials").value.trim(),
        template_materials: document.getElementById("templateMaterials").value.trim(),
        step: document.getElementById("step").value,
        template_type: document.getElementById("templateType").value || null,
        count: Number(document.getElementById("count").value || 1),
        task_note: document.getElementById("taskNote").value.trim()
      };
    }

    async function submitClipJob(autostart) {
      const payload = gatherClipForm(autostart);
      if (!payload.standard_process && !payload.operation_requirements) {
        alert("请至少填写标准流程或操作要求。");
        return;
      }
      if (!payload.raw_video_materials && !payload.mounted_material_path) {
        alert("请填写原始视频素材或挂载素材目录。");
        return;
      }
      const task = await api("/api/clip-editor/jobs", {
        method: "POST",
        body: JSON.stringify(payload)
      });
      selectedTask = task.id;
      await refresh();
    }

    async function startExistingTask(id) {
      selectedTask = id;
      await api(`/api/tasks/${id}/start`, { method: "POST", body: "{}" });
      await refresh();
    }

    async function refresh() {
      const [roles, employees, skills, tasks] = await Promise.all([
        api("/api/roles"),
        api("/api/employees"),
        api("/api/skills"),
        api("/api/tasks")
      ]);
      renderRoles(roles);
      renderEmployees(employees);
      renderSkills(skills);
      renderTaskLists(tasks);
      const task = selectedTask ? tasks.find(item => item.id === selectedTask) : tasks.slice().reverse()[0];
      if (task) {
        selectedTask = task.id;
        renderTaskDetail("employeeTaskDetail", task, true);
        renderTaskDetail("managerTaskDetail", task, false);
      }
    }

    function renderRoles(items) {
      document.getElementById("roles").innerHTML = items.map(role => `
        <div class="card">
          <div class="title-row"><strong>${role.name}</strong><span class="badge">${role.id}</span></div>
          <div class="hint" style="margin-top:8px;">${role.summary}</div>
        </div>
      `).join("");
    }

    function renderEmployees(items) {
      document.getElementById("employees").innerHTML = items.map(employee => `
        <div class="card">
          <div class="title-row"><strong>${employee.name}</strong><span class="badge">${employee.status}</span></div>
          <div class="hint" style="margin-top:8px;">${employee.summary}</div>
          <h3 style="margin-top:12px;">当前工作流</h3>
          <div class="hint">${employee.default_workflow.map(item => "· " + item).join("<br>")}</div>
        </div>
      `).join("");
    }

    function renderSkills(items) {
      const canSee = currentRole !== "employee";
      if (!canSee) return;
      if (!items.length) {
        document.getElementById("skills").innerHTML = '<p class="hint">暂无沉淀记录。员工提交任务后，标准流程和操作要求会自动进入这里。</p>';
        return;
      }
      document.getElementById("skills").innerHTML = items.slice().reverse().map(skill => `
        <div class="card">
          <div class="title-row"><strong>${skill.name}</strong><span class="badge">${skill.rules.length} 条规则</span></div>
          <div class="hint" style="margin-top:8px;">${skill.summary}</div>
          <div style="margin-top:8px;">
            ${skill.rules.slice(0, 8).map(rule => `<div class="card" style="padding:8px;margin-top:6px;"><strong>${rule.category}</strong> / ${rule.enforcement}<br><span class="hint">${rule.rule_value}</span></div>`).join("")}
          </div>
        </div>
      `).join("");
    }

    function renderTaskLists(items) {
      const sorted = items.slice().reverse();
      const html = sorted.length ? sorted.map(task => renderTaskCard(task)).join("") : '<p class="hint">暂无任务。</p>';
      document.getElementById("employeeTasks").innerHTML = html;
      document.getElementById("managerTasks").innerHTML = html;
    }

    function renderTaskCard(task) {
      const startButton = task.status === "pending" ? `<button class="secondary" onclick="event.stopPropagation();startExistingTask('${task.id}')">开始</button>` : "";
      return `
        <div class="card task ${selectedTask === task.id ? "active" : ""}" onclick="selectedTask='${task.id}';refresh();">
          <div class="title-row">
            <strong>${task.title}</strong>
            <span class="status ${task.status}">${task.status}</span>
          </div>
          <div class="hint">${task.current_step || ""}</div>
          <progress max="100" value="${task.progress || 0}"></progress>
          <div class="actions">${startButton}</div>
        </div>
      `;
    }

    function renderTaskDetail(id, task, employeeMode) {
      const el = document.getElementById(id);
      if (!el || !task) return;
      const clipInputs = task.params?.clip_inputs || {};
      el.innerHTML = `
        <h2>任务详情</h2>
        <div class="card">
          <div class="title-row"><strong>${task.id}</strong><span class="status ${task.status}">${task.status}</span></div>
          <div class="hint" style="margin-top:8px;">
            阶段：${task.current_step || "等待"}<br>
            生成数量：${task.params?.count || "-"}<br>
            ${employeeMode ? "" : `沉淀记录：${task.skill_id || "无"}<br>`}
            素材：${(task.material_paths || []).join("；") || "未登记"}
          </div>
          <h3 style="margin-top:12px;">员工提交内容</h3>
          <div class="hint">
            标准流程：${clipInputs.standard_process || "-"}<br>
            操作要求：${clipInputs.operation_requirements || "-"}<br>
            参考样片：${clipInputs.reference_samples || "-"}<br>
            Logo：${clipInputs.brand_logo_path || "-"}<br>
            字体：${clipInputs.font_preference || "-"}<br>
            BGM：${clipInputs.bgm_path || "-"}<br>
          </div>
          <h3 style="margin-top:12px;">运行日志</h3>
          <div class="log">${(task.logs || []).join("\n")}</div>
          <h3 style="margin-top:12px;">产物</h3>
          ${(task.artifacts || []).length ? task.artifacts.map(artifact => `
            <div class="card" style="margin-top:8px;">
              <a href="/artifact/${encodeURIComponent(artifact.path)}" target="_blank">${artifact.name}</a>
              <div class="hint">${artifact.size_mb || 0} MB</div>
            </div>
          `).join("") : '<p class="hint">暂无产物。</p>'}
          ${task.error ? `<h3 style="color:var(--danger);margin-top:12px;">错误</h3><div class="log">${task.error}</div>` : ""}
        </div>
      `;
    }

    document.getElementById("roleSelect").addEventListener("change", event => {
      currentRole = event.target.value;
      applyRole();
      refresh();
    });

    applyRole();
    refresh();
    setInterval(refresh, 1500);
  </script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "DigitalEmployeePlatform/0.2"

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/":
                text_response(self, INDEX_HTML)
            elif path == "/api/roles":
                json_response(self, ROLES)
            elif path == "/api/employees":
                json_response(self, REGISTRY.list())
            elif path == "/api/skills":
                json_response(self, STORE.list("skills"))
            elif path == "/api/tasks":
                json_response(self, STORE.list("tasks"))
            elif path.startswith("/api/tasks/"):
                task_id = path.rsplit("/", 1)[-1]
                task = STORE.get("tasks", task_id)
                json_response(self, task or {"error": "not found"}, 200 if task else 404)
            elif path.startswith("/artifact/"):
                self.send_artifact(unquote(path[len("/artifact/"):]))
            else:
                text_response(self, "Not found", 404, "text/plain; charset=utf-8")
        except Exception as exc:
            json_response(self, {"error": str(exc)}, 500)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            payload = read_body(self)
            if path == "/api/clip-editor/jobs":
                json_response(self, create_clip_editor_job(payload), 201)
            elif path == "/api/skills":
                skill = learn_skill(
                    employee_id=payload.get("employee_id") or "clip_editor",
                    name=payload.get("name") or "未命名 SOP",
                    source_text=payload.get("source_text") or "",
                    source_type=payload.get("source_type") or "text",
                )
                json_response(self, STORE.insert("skills", skill.to_dict()))
            elif path == "/api/tasks":
                json_response(self, create_task(payload), 201)
            elif path.startswith("/api/tasks/") and path.endswith("/start"):
                task_id = path.split("/")[-2]
                json_response(self, start_task(task_id))
            else:
                text_response(self, "Not found", 404, "text/plain; charset=utf-8")
        except Exception as exc:
            json_response(self, {"error": str(exc)}, 400)

    def send_artifact(self, raw_path: str):
        target = Path(raw_path).resolve()
        allowed_roots = [
            (BASE_DIR / "artifacts").resolve(),
            Path(r"D:\Codex\auto_clip\output").resolve(),
        ]
        if not any(target == root or root in target.parents for root in allowed_roots):
            text_response(self, "Forbidden", 403, "text/plain; charset=utf-8")
            return
        if not target.exists() or not target.is_file():
            text_response(self, "Not found", 404, "text/plain; charset=utf-8")
            return
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(target.stat().st_size))
        self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{quote(target.name)}")
        self.end_headers()
        with target.open("rb") as fh:
            while True:
                chunk = fh.read(1024 * 1024)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    print("Digital Employee Platform: http://127.0.0.1:8765")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
