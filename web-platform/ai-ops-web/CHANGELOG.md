# 更新日志

## 2026-07-01 — 前后端鉴权链 + 视频处理修复

### 修复

- **JWT `sub` 字段类型**：`create_access_token` 将 `user_id` 转为字符串，`get_current_user` 解码时转回 `int`。`python-jose` 要求 `sub` 必须是 string，传 `int` 导致 token 生成后无法验证（`Subject must be a string`）
- **`datetime.utcnow()` → `datetime.now(timezone.utc)`**：Python 3.12+ 已废弃
- **前端路由守卫**：`router.beforeEach` 检查 token 有效性（含过期检测），未登录自动跳 `/login`
- **前端 API 客户端**：`ProjectWizard.vue`、`SOPLEarner.vue`、`Admin.vue` 从原始 `axios` 改为 `apiClient`（带 auth interceptor），修正所有 API 路径去掉 `/api` 前缀
- **登录成功跳转**：`/clip` → `/create`（路由表中不存在 `/clip`）
- **Vite 代理端口**：`8000` → `9000`
- **subprocess 编码**：`video.py` 中 `ffprobe`/`ffmpeg` 调用显式指定 `encoding="utf-8", errors="replace"`，修复 Python 3.14 Windows 下子进程默认 GBK 编码导致 FFmpeg 输出解码崩溃
- **Redis 降级**：默认地址改为 `localhost`；SSE 端点 Redis 不可用时优雅退出
- **API 403 拦截**：`client.ts` 同时处理 401 和 403（`HTTPBearer` 无 token 时返回 403）

## 2026-06-30 — Python 3.14 兼容性修复

### 依赖版本调整

- **pydantic** `==2.9.2` → `>=2.11.0`：旧版依赖的 `pydantic-core==2.23.4` 内置 PyO3 0.22.2 最高只支持 Python 3.13，在 3.14 上 `PyUnicode_DATA` 等 C API 被移除导致编译失败
- **Pillow** `==10.4.0` → `>=11.0.0`：10.4.0（2024年）没有 cp314 预编译 wheel，每次从源码编译耗时长
- **passlib[bcrypt]** `==1.7.4` → **bcrypt** `>=4.0`：passlib 2020 年停更，不兼容 bcrypt 5.x 的 API 变更（`__about__` 属性移除），改用 bcrypt 原生 API

### 新增

- `app/utils/security.py`：封装 `hash_password()` / `verify_password()`，替代 passlib
- 项目根 `CHANGELOG.md`

### 修复

- `app/database.py`：SQLite 数据库路径 `app/data/db/` 不存在时自动创建父目录
- `api/seed.py`：同上，确保 `seed.py` 在任意工作目录执行都不会因父目录缺失而失败
