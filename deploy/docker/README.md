# 吉利德 AI4BI Docker 运维

生产主机为 `10.3.97.198`，Compose 项目名为 `gilead`，服务器目录为 `/opt/gilead-compose`。应用入口是 [80 端口](http://10.3.97.198/)，平台入口是 [8080 端口](http://10.3.97.198:8080/)。分享页使用 3840，S3 签名下载使用 9000。

## 日常操作

以 `ubuntu` 登录服务器后进入管理目录。

```sh
sudo -i
cd /opt/gilead-compose
docker compose ps
docker compose logs --tail=100 -f application platform
```

重启单个应用可运行 `docker compose restart application` 或 `docker compose restart platform`。运行 `docker compose up -d --wait` 会按依赖顺序启动整套服务并检查健康状态。Docker 已设为开机启动，七个服务的重启策略均为 `unless-stopped`。

| Compose 服务 | 用途 | 数据或配置 |
| --- | --- | --- |
| `nginx` | 应用、平台、分享和 S3 入口，以及本机 OpenSearch 认证代理 | `/etc/nginx`，访问日志在 `/var/log/nginx` |
| `application` | 应用后端和应用前端 | `gilead_app` 库，文件在 `/var/lib/gilead-ai4bi/application` |
| `platform` | 平台 API 和后台任务进程 | `gilead_app` 库，文件在 `/var/lib/gilead-ai4bi/platform`，日志在 `/var/log/gilead-platform` |
| `postgres` | PostgreSQL 16.16，承载 `gilead_source` 和 `gilead_app` | `/var/lib/postgresql/16/main` |
| `redis` | Redis 6.0.16 | `/var/lib/redis`，配置在 `/etc/redis` |
| `s3` | SeaweedFS 4.54，桶名为 `gilead-files` | 对象在 `/var/lib/gilead-ai4bi/objects`，元数据在 `gilead_app.object_store` |
| `opensearch` | OpenSearch 3.10.0，承载 DDI 向量和知识索引 | `/var/lib/gilead-ai4bi/search`，日志在 `/var/log/gilead-search` |

本次沿用单机 Linux 的 `host` 网络，应用配置中的本机地址、SSH 隧道和 S3 签名地址可继续使用。数据目录通过绑定挂载持久化。数据库可在容器里直接管理。

```sh
docker compose exec -u postgres postgres psql -d gilead_source
docker compose exec -u postgres postgres psql -d gilead_app
```

## Compose 环境文件

| 仓库模板 | 服务器配置源 | Compose 的读取位置 |
| --- | --- | --- |
| [application.env](env-templates/application.env) | `/etc/gilead-ai4bi/application.env` | `/etc/gilead-ai4bi/compose/application.env` |
| [platform.env](env-templates/platform.env) | `/etc/gilead-ai4bi/platform.env` | `/etc/gilead-ai4bi/compose/platform.env` |
| [compose.env](env-templates/compose.env) | `/opt/gilead-compose/.env` | Compose 从项目目录读取镜像标签 |

应用模板包含生产配置的 37 项，平台模板包含 30 项。首次配置主机时，以 root 身份从仓库的 `deploy/docker` 目录执行以下命令，仅创建缺少的文件。

```sh
[ -d /etc/gilead-ai4bi ] || install -d -m 0700 /etc/gilead-ai4bi
[ -d /opt/gilead-compose ] || install -d -m 0755 /opt/gilead-compose
for service in application platform; do
    target="/etc/gilead-ai4bi/$service.env"
    if [ ! -e "$target" ]; then
        install -m 0600 "env-templates/$service.env" "$target"
    fi
done
if [ ! -e /opt/gilead-compose/.env ]; then
    install -m 0600 env-templates/compose.env /opt/gilead-compose/.env
fi
```

在服务器的两份配置源中填入所有 `__SET_…__` 项。数据库连接串中的密码使用 URL 百分号编码，应用的 `XIAOYING_MASTER_KEY` 使用 Fernet 格式，平台的 `PASSWORD_ENCRYPTION_KEY` 为 64 位十六进制字符。接入已有数据时沿用原有加密密钥。更换主机时一并调整对外地址、CORS 来源、模型服务地址和本机可用的镜像标签。

在 `/opt/gilead-compose` 运行以下检查和导出命令。`refresh-env.py` 按 systemd 的规则解析配置源，生成 Compose 使用的两份 `format: raw` 文件。

```sh
(
    set -eu
    cd /opt/gilead-compose
    if grep -qE '^[A-Z][A-Z0-9_]*=.*__SET_' /etc/gilead-ai4bi/application.env /etc/gilead-ai4bi/platform.env; then
        echo '请先在 /etc/gilead-ai4bi 的配置源中填完凭证。' >&2
        exit 1
    fi
    ./refresh-env.py
    docker compose config --quiet
)
```

## 主机配套配置

[host](host/) 按服务器上的绝对路径保存项目配置。带 `.example` 后缀的文件在目标机去掉后缀，并将占位符换成该环境的凭证。

- Nginx 站点位于 `/etc/nginx/sites-available/gilead-ai4bi`，由 `sites-enabled/gilead-ai4bi` 链接启用。站点引用的上传规则取自 [workbook-uploads.conf](../nginx/workbook-uploads.conf)，安装位置为 `/etc/nginx/snippets/gilead-workbook-uploads.conf`。搜索代理另从 `/etc/nginx/gilead-search.htpasswd` 读取认证信息。
- Redis 配置保留服务器生效的指令，`requirepass` 与平台的 `REDIS_PASSWORD` 使用同一密码。SeaweedFS 的 `filer.toml` 配置元数据库，`s3.json` 定义管理员及业务访问身份。OpenSearch 的单机配置在 `host/opt/gilead-ai4bi/opensearch-3.10.0/config/`。
- `host/etc/systemd/system/` 包含 GitLab Runner、原生服务和回退保护配置。Docker 管理数据时，主机上的 `/opt/gilead-compose/.docker-owns-state` 标记阻止原生服务同时接管。Runner 认证令牌由服务器提供，项目的 sudoers 文件由 root 持有，权限为 `0440`。
- [原生发布目录的知识文档](native/application/knowledge_gilead/) 保存了 `/opt/gilead-ai4bi/application/knowledge_gilead` 的四份指标口径、字段与实验室说明，供原生回退使用。Git 发布的应用从[仓库知识目录](../../knowledge_gilead/)构建。

## 从内网或 VPN 直连 PostgreSQL

数据库客户端使用主机 `10.3.97.198`、端口 `5432`，SSL 模式选 `require`。所有能路由到这个内网地址的 IPv4 来源都可以发起连接。`admin` 可以登录 `gilead_source` 和 `gilead_app`，`gilead_source_read` 用于只读查询 `gilead_source`。以下命令会提示输入数据库密码。

```sh
psql "host=10.3.97.198 port=5432 dbname=gilead_source user=gilead_source_read sslmode=require" -W
psql "host=10.3.97.198 port=5432 dbname=gilead_app user=admin sslmode=require" -W
```

容器挂载宿主机的 `/etc/postgresql/16/main`。其中 `conf.d/90-gilead-access.conf` 配置回环和内网监听，`pg_hba.conf` 通过 `include gilead-debug.hba` 加载远程 TLS 和 SCRAM 认证规则。两个配置文件见 [postgres-access](postgres-access/)。

## 更新配置与程序

在生产服务器上运行以下命令，从 GitLab 拉取应用端 `master` 和平台端 `main`，按锁文件构建前端并发布应用、平台和网关。

```sh
sudo /opt/gilead-compose/deploy-from-git.sh
```

也可以进入应用项目的 [GitLab 流水线](https://newgitlab.digitalchina.com/gilead/gilead-ai4bi/pipelines)，打开 `master` 流水线并点击 `deploy_production` 的运行按钮。生产 Runner 仅接收这个项目受保护分支上的带标签任务。流水线先检查两个仓库的读取权限和两端服务健康，再等待有权限的成员手动发布。

首次安装时，将同目录的脚本放入 `/opt/gilead-compose`，使用 `git-deploy/id_ed25519` 和 `git-deploy/known_hosts` 配置两个仓库的只读部署密钥。前端构建使用 `/opt/gilead-ai4bi/toolchains/node-v22.22.3`，Python 运行时沿用现有 Compose 构建目录。

脚本会在切换前完成构建，验证两端健康检查和实际返回的页面。切换失败时恢复上一个版本。每次发布的 Git 提交和回退配置保存在 `/var/backups/gilead-docker/releases/`。

应用端和平台端的配置源分别是 `/etc/gilead-ai4bi/application.env` 和 `/etc/gilead-ai4bi/platform.env`。修改后在管理目录执行以下命令，刷新供 Compose 读取的配置并重建受影响的容器。配置文件仅对服务器管理员开放。

```sh
./refresh-env.py
docker compose up -d --wait
```

版本号记录在管理目录的 `.env`。发布新程序时，将审核过的 Linux 发布文件更新到 `/opt/gilead-ai4bi`，包括应用代码、已构建的前端和相应的 Python 依赖。运行 `./prepare-release.sh` 准备镜像构建目录，给 `.env` 中的 `RELEASE_TAG` 设置新的版本，再运行以下命令。旧标签可用于回退到仍兼容当前数据库结构的镜像版本。

```sh
docker compose build
docker compose up -d --no-build --wait
```

单独发布问数应用时，可在 `.env` 中设置 `APPLICATION_RELEASE_TAG` 和 `NGINX_RELEASE_TAG`，执行 `docker compose build application nginx` 和 `docker compose up -d --no-deps --wait application nginx`。两个变量均可使用已有镜像标签回退。全栈统一发版时，将两个服务标签同步到新的 `RELEASE_TAG`，或清除这两个覆盖值以继承统一版本。

## 本次切换与恢复

2026 年 11 月 21 日北京时间 21:58，正式地址已由 Docker 提供服务。两个数据库的逻辑备份均已在隔离容器中实际还原。切换前后已逐行比较 6 张数据源表，合计 233,770 行，并比对 17 张应用和平台表、两个业务搜索索引及 S3 对象清单。已从内网浏览器登录两端，并通过 SSH 隧道访问两个数据库、Redis 和带认证的 OpenSearch。平台已验证业务 SQL、向量检索和 S3 签名下载。应用容器已验证与模型端点的 TLS 连接。

本次备份在服务器 `/var/backups/gilead-docker/20261121T134354Z/`，仅限服务器管理员访问。目录内含两个数据库的逻辑备份、角色定义、停服时的数据与配置归档、七个 Docker 镜像归档及 SHA-256 校验文件。镜像归档可以通过 `docker image load -i images.tar.gz` 导入。

原生服务已停用。需要退回原生部署时，在 `/opt/gilead-compose` 执行 `./rollback-to-native.sh`。脚本会短暂停服，先关闭项目容器，再用原服务接管当前数据目录并检查两个入口。恢复到历史备份是另一项操作，需要选择相应的备份时间点。
