# Observability Archive (`roles/vhosts/obs_archive`)

独立部署、运维与下线 **JuiceFS + `victoria-archive-otlp`（原生 Basic Auth）+ 元数据每日备份** 的主机级可观测归档栈，用于替代旧版基于 SIT + S3FS + vmauth 的 `victoria_archive` Role。

---

## 1. 唯一职责与目录结构

本 Role 负责在明确指定的一台 Debian `x86_64` 宿主机上收敛可观测归档存储与 HTTPS 接入，管理以下紧密耦合的 4 个单元：

1. `obs-archive-juicefs.service`：JuiceFS FUSE 挂载（默认 `sqlite3://`，也支持切换外部共享元数据库）。
2. `obs-ingest-receiver.service`：`victoria-archive-otlp -mode=ingest` OTLP 写入接收器（`127.0.0.1:18438`）。
3. `obs-archive-reader.service`：`victoria-archive-otlp -mode=read` 只读查询接口（`127.0.0.1:18439`）。
4. `obs-archive-jfs-backup.{service,timer}`：当使用 `sqlite3://` 元数据时，每日导出 `juicefs dump` 并按保留天数本地轮转清理。

同时通过 `obs_archive_decommission: true` 提供旧节点安全停用与 Fluxgate 站点摘除流程（不删除远端对象存储数据）。

```text
playbooks/
├── pull_obs_archive.yml                      # 独立入口（hosts: localhost）
└── roles/vhosts/obs_archive/
    ├── README.md
    ├── defaults/main.yml                     # 默认开关、端口、S3 降本参数、路径约定
    ├── handlers/main.yml                     # systemd daemon-reload / restart / fluxgate reload
    ├── tasks/
    │   ├── main.yml                          # 前置断言、账号与目录、SHA-256 校验下载
    │   ├── services.yml                      # 渲染 systemd unit/timer、备份脚本与 Fluxgate 片段
    │   ├── verify.yml                        # 挂载点、本地端口、TLS 与匿名 401 拒绝探活
    │   └── decommission.yml                  # 迁移切流后下线旧节点服务（不删远端对象存储）
    └── templates/
        ├── obs-archive-juicefs.service.j2
        ├── obs-ingest-receiver.service.j2
        ├── obs-archive-reader.service.j2
        ├── obs-archive-jfs-backup.service.j2
        ├── obs-archive-jfs-backup.timer.j2
        ├── obs-archive-jfs-backup.sh.j2
        └── fluxgate-site.conf.j2
```

---

## 2. Fluxgate HTTPS 入口与端点约定

新独立节点同样以本机 **Fluxgate** 作为唯一的 HTTPS 入口代理（前置要求 `fluxgate.service` 已运行且加载 `/etc/fluxgate/conf.d/*.conf`）。
为遵守 `AGENTS.md` 禁止在 Role 默认变量中硬编码生产域名的约束，`defaults/main.yml` 将域名保持为空字符串，由部署变量显式传入生产端点：

- **写入端点域名**（`obs_archive_ingest_domain`）：例如 `obs-ingest.svc.plus` -> Fluxgate 代理到 `127.0.0.1:18438`（`obs-ingest-receiver.service`）
- **只读查询端点域名**（`obs_archive_reader_domain`）：例如 `obs-archive.svc.plus` -> Fluxgate 代理到 `127.0.0.1:18439`（`obs-archive-reader.service`）

TLS 证书与私钥支持统一传入（`obs_archive_tls_cert` / `obs_archive_tls_key`）或按端点覆盖（`obs_archive_ingest_tls_*` / `obs_archive_reader_tls_*`）。执行期会校验证书链、域名 SAN/CN 及证书与私钥公钥匹配。

---

## 3. 核心变量与边界设计（`defaults/main.yml`）

### 3.1 角色开关与目标校验

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `obs_archive_enabled` | `false` | 显式设为 `true` 才启用收敛。 |
| `obs_archive_decommission` | `false` | 设为 `true` 时执行旧节点下线流程。 |
| `obs_archive_target` | `""` | 必须与目标机 `ansible_facts.fqdn` 完全一致。 |
| `obs_archive_ingest_enabled` | `true` | 是否部署写入服务（端口 `18438`）。 |
| `obs_archive_reader_enabled` | `true` | 是否部署只读服务（端口 `18439`）。 |
| `obs_archive_backup_enabled` | `true` | 仅当 `obs_archive_meta_url` 为 `sqlite3://` 时生效。 |

### 3.2 JuiceFS 元数据、二进制校验与凭据边界

- **元数据连接**：`obs_archive_meta_url` 默认 `"sqlite3:///var/lib/victoria-archive-jfs/meta.db"`，保留参数化以支持后续切换到 `postgres://` 实现多机读写分离。
- **二进制 Pin**：`obs_archive_jfs_url` / `obs_archive_jfs_sha256`、`obs_archive_otlp_url` / `obs_archive_otlp_sha256` 均为必填 HTTPS 地址与 64 位小写 SHA-256 校验和。
- **加密凭据前置（`systemd-creds`，root 属主且权限必须为 `0600`）**：
  - `/etc/credstore.encrypted/victoria-archive-bootstrap`（JuiceFS 对象存储启动凭据）
  - `/etc/credstore.encrypted/obs-ingest-auth`（写入端 Basic Auth，`obs_archive_ingest_enabled: true` 时必填）
  - `/etc/credstore.encrypted/obs-archive-auth`（只读端 Basic Auth，`obs_archive_reader_enabled: true` 时必填）
  - `/etc/victoria-archive-jfs/aws-config`（对象存储区域/端点配置，root `0600`）

---

## 4. S3 请求次数成本默认优化（源头合并 + 本地 SSD 缓存 + 延迟回写）

可观测指标/日志默认配置按“**压低 S3 `PUT` / `GET` / `HEAD` / `LIST` 请求次数与单核 CPU 抖动**”原则设定，避免小块高频直写 S3 与 64 MiB 内存缓存淘汰导致的重复回源。

### 4.1 JuiceFS 挂载默认参数（`obs-archive-juicefs.service.j2`）

| 优化维度 | 默认参数 | 降本与性能机制 |
| --- | --- | --- |
| **写合并与延迟上传** | `--writeback`<br>`--upload-delay=60s`<br>`--max-uploads=4` | 小块写入先落本地 SSD 暂存，延迟 60s 合并后台批量上传，显著削减 S3 `PUT` 请求次数（最多存在 60s 未落 S3 窗口；服务正常停止会通过 `juicefs umount` 冲刷待传队列）。 |
| **本地 SSD 读缓存** | `--cache-dir=/var/cache/victoria-archive-jfs`<br>`--cache-size=4096`（MiB）<br>`--cache-large-write`<br>`--cache-eviction=lru`<br>`--cache-expire=72h` | 用本地 SSD 替代 64 MiB 内存缓存；`--cache-large-write` 将新写入的完整块直接留在本地缓存，近期回查无需再次触发 S3 `GET`；`lru` + `72h` 过期避免缓存无限膨胀。 |
| **元数据与目录缓存** | `--attr-cache=30s`<br>`--entry-cache=30s`<br>`--dir-entry-cache=30s`<br>`--open-cache=60s`<br>`--readdir-cache` | 降低 `obs-archive-reader` 扫描归档目录时的频繁属性查询与 SQLite/FUSE 开销，同时配置 `AWS_EC2_METADATA_DISABLED=true` 杜绝无效 IMDS 探测。 |
| **预取与缓冲** | `--buffer-size=128`<br>`--prefetch=1` | 将内存缓冲控制在 128 MiB，保持 `prefetch=1` 避免并发预读放大无效 S3 `GET`。 |

### 4.2 `victoria-archive-otlp` 与本地备份参数

- **写入并发收敛**：`obs_archive_ingest_concurrency: 4`（低于程序默认 `16`），减轻小规格实例并发写入碎片化。
- **元数据备份本地轮转**：`obs-archive-jfs-backup` 每日（`OnCalendar=daily`，`RandomizedDelaySec=10m`）执行 `juicefs dump` 导出到本地 `{{ obs_archive_meta_dir }}/backups/` 并清理 7 天前备份，不把每日全量元数据快照高频覆盖到 S3。

### 4.3 上游采集器配套默认建议（`vector` / `vector-otlp`）

向 `obs-ingest.svc.plus/ingest/otlp` 推送数据的采集端（如 `otlphttp/archive` sink）建议配套采用低频大包参数，使源头请求频率先降低一个数量级：

- `batch.min_size`: `>= 262144`（256 KiB）
- `batch.max_size`: `1048576` ~ `2097152`（1–2 MiB）
- `batch.flush_timeout`: `30s` ~ `60s`
- `compression`: `gzip` 或 `zstd`

---

## 5. 三权分立与幂等约束

- **进程最小权限**：`obs-ingest-receiver` 与 `obs-archive-reader` 均以非特权系统账号 `victoria-archive`（`nologin`）运行，启用 `NoNewPrivileges=yes`、`PrivateDevices=yes`、`ProtectSystem=strict`、`ProtectHome=yes`、`CapabilityBoundingSet=`。
- **挂载读写隔离**：写入端仅授予 `ReadWritePaths={{ obs_archive_mount_point }}`，只读端仅授予 `ReadOnlyPaths={{ obs_archive_mount_point }}`；两者均通过 `BindsTo=obs-archive-juicefs.service` 与挂载服务绑定生命周期。
- **安全停机冲刷**：`obs-archive-juicefs.service` 配置 `ExecStop=/usr/local/bin/juicefs umount ...` 与 `TimeoutStopSec=90s`，确保 `--writeback` 队列在卸载前完成冲刷。
- **独立核验（`verify.yml`）**：收敛后自动检查 `findmnt` 挂载类型为 `fuse.juicefs`、本机回环端口 `18438`/`18439` 监听就绪，以及向两个 HTTPS 域名发起匿名请求均返回 `401`。

---

## 6. 新节点部署与从旧节点迁移顺序（SQLite 元数据）

由于 `sqlite3://` 仅支持单机独占挂载写入，跨节点迁移必须严格按顺序执行：

### 6.1 新独立节点部署示例（推荐 >= 2 vCPU / >= 4 GiB RAM / 本地 SSD）

在目标机准备加密凭据、TLS 证书及 `/etc/ansible-pull/obs-archive.yml`（非敏感参数，其中设置 `obs_archive_ingest_domain: obs-ingest.svc.plus`、`obs_archive_reader_domain: obs-archive.svc.plus`、`obs_archive_target: <new-fqdn>` 等）：

```sh
# 1. 只读预检（验证 FQDN、Fluxgate、TLS 证书与 0600 凭据）
ansible-pull -U https://github.com/ai-workspace-infra/playbooks.git \
  -C "$PLAYBOOKS_COMMIT" -d /var/lib/ansible-pull/obs-archive \
  -i localhost, -e @/etc/ansible-pull/obs-archive.yml --check pull_obs_archive.yml
```

### 6.2 从 `hk-xconnect-01` 迁出并切流

1. **停写并导出一致的 SQLite `meta.db`**：在旧节点依次停止 `obs-ingest-receiver`、`obs-archive-reader`，再停止 `obs-archive-juicefs`（等待 `juicefs umount` 冲刷 writeback 块并完成 SQLite WAL checkpoint）。
2. **拷贝元数据到新节点**：将旧节点 `/var/lib/victoria-archive-jfs/meta.db` 复制到新节点同路径（连同提前交付的 `/etc/credstore.encrypted/*`、`/etc/victoria-archive-jfs/aws-config` 与 Fluxgate TLS 证书）。
3. **新节点拉起并探活**：去掉 `--check` 执行 `pull_obs_archive.yml`，确认 `verify.yml` 全部通过且历史数据可读。
4. **DNS / 入口切流**：通过 IaC/GitOps 将 `obs-ingest.svc.plus` 与 `obs-archive.svc.plus` 切向新节点，核验边缘节点（如 `hk-xconnect-01`）的 `vector-otlp.service` 上报成功。
5. **下线旧节点服务**：在旧节点运行 `pull_obs_archive.yml` 并传入 `obs_archive_decommission=true`（`obs_archive_target=<old-fqdn>`），自动停用并移除旧节点 4 个服务单元、备份脚本与 Fluxgate 站点片段；远端 S3 数据保持不动。
