# 部署

| 场景 | 节点 | 运行方式 | 入口 |
|---|---|---|---|
| [本机 Mac](#2-本机-mac) | `fnt` | 前台或菜单栏 | 回环；可选 Cloudflare Tunnel |
| [AWS EC2](#3-aws-ec2主节点) | `snt` | 容器（`app-snt-cloud` 模块） | Cloudflare Tunnel，无入站端口 |
| [中国大陆阿里云 ECS](#4-中国大陆阿里云-ecs只读-node) | `ynt` | systemd | HTTPS 8443，只放行 `snt` |

节点之间的关系见 [cluster.md](cluster.md)。建议先部署 `ynt`，再部署 `snt`，最后配置 `fnt`。

`app-ynt-cloud` 里现有的 fortress 模块仍按旧实现编写（`system.yaml`、`services.yaml`、`--setting-path`、旧的 extras），不能直接部署当前代码，第 4 节写的是手动步骤。

## 1. 配置文件

一个节点一个 YAML，默认 `settings/node.yaml`，密钥放在同目录的 `.env`。未知字段会导致启动失败。

```yaml
name: ynt                      # 节点名：字母、数字、_、-，最长 32
host: 127.0.0.1                # 默认；非回环地址必须配 TLS
port: 8800                     # 默认
secret: ${FORTRESS_NODE_SECRET}   # 至少 32 字符，`fortress secret` 生成
# tls_certfile: /etc/fortress/tls.crt
# tls_keyfile: /etc/fortress/tls.key
work_dir: ./local/node         # 默认；日志、查询结果、机器快照、节点缓存
log_level: INFO

vaults:                        # 至少一个
  - name: ynt_cn
    filesystem: oss            # local | oss | s3
    bucket: my-bucket          # local 时是目录
    prefix: fortress
    region: cn-shanghai        # oss、s3 必填
    in_vpc: true               # OSS 内网 endpoint
    # access_key_id / access_key_secret：不配则用实例角色
    # endpoint：只用于 S3 兼容服务
    # sources: [tushare]       # 只提供这些 source，默认全部
```

其他可选段：`query`（见 [architecture.md](architecture.md) 第 4 节）、`tasks`（第 5 节）、`machine`、`hub`（见 [cluster.md](cluster.md) 第 3 节）。

## 2. 本机 Mac

前置：Python 3.11 或 3.12、uv、能读引擎仓库 `app-fortress-region` 的 git 凭据。

```bash
make env
uv run fortress secret         # 写进 settings/.env
```

`settings/.env`：

```bash
FORTRESS_NODE_SECRET=<上一步的输出>
```

`settings/node.yaml`，带本机网页的最小配置：

```yaml
name: fnt
secret: ${FORTRESS_NODE_SECRET}
vaults:
  - name: fnt_local
    filesystem: local
    bucket: ./local/vault
hub: {}                        # 网页在 8802，只限本机
```

启动和验证：

```bash
uv run fortress start          # 或 make up
curl http://127.0.0.1:8800/health
# 浏览器打开 http://127.0.0.1:8802
```

常驻到菜单栏（登录时启动，固定读 `settings/node.yaml`）：

```bash
make mac-install               # 状态：make mac-status；卸载：make mac-uninstall
```

日志在 `logs/menubar.log`、`logs/launchd.log` 和 `local/node/logs/node.log`。

本地 vault 要先压缩才能查询：

```python
from fortress_region.runtime import RuntimeETL

RuntimeETL.run(
    {
        "vault": {"filesystem": "local", "bucket": "./local/vault"},
        "source": {"provider": "akshare"},
        "action": "compact",
    },
    env={},
)
```

可选：

- 让公网访问本机：按 [cloudflare.md](cloudflare.md) 建隧道和 Access，并补上 `hub.access`、`web`、`mcp`。
- 汇总 `snt`：在 `hub.peers` 里加 `endpoint: https://<snt-node 主机名>`、node secret 和 Access service token，见 [auth.md](auth.md) 第 2 节。

## 3. AWS EC2（主节点）

由 `app-snt-cloud` 的 fortress 模块部署：`pulumi up` 在本机构建 `linux/amd64` 镜像、推到 ECR，再经 SSM 在实例上用容器运行。实例、bucket、IAM、Cloudflare 隧道和 Access、定时的 Glue 任务都由模块管理。

前置：

- 本机有 Docker、uv，git 凭据能读 `app-fortress` 和 `app-fortress-region`。
- SSM 里已有 SecureString `/fortress/snt/env`，内容是 `NAME=value` 行，至少有 `FORTRESS_YNT_NODE_SECRET`。
- 环境变量 `CLOUDFLARE_API_TOKEN`。

在 `app-snt-cloud` 根目录：

```bash
make preview P=snt A=prod M=fortress
make deploy P=snt A=prod M=fortress
```

手写的配置只有 `components/setting/instances/snt/node.yaml`，模块补上 `name`、`secret`、bucket、`hub.access`、`web`、`mcp` 和 `peers`。

镜像和 Glue 用的引擎版本都是 `uv.lock` 锁定的那一个。升级引擎：`uv lock --upgrade-package app-fortress-region`，推送后再部署。

`fnt` 访问 `snt` 需要的值从 `make outputs P=snt A=prod M=fortress SECRETS=1` 里取：`settings/snt/secret`，以及 `cloudflare/access/fortress/snt/client-id`、`client-secret`。

节点上排错（经 SSM Session Manager）：

```bash
sudo docker ps
sudo docker logs --tail 100 fortress
sudo systemctl status cloudflared
```

## 4. 中国大陆阿里云 ECS（只读 node）

大陆访问 GitHub 和 PyPI 不稳定，所以在本机打好 wheel 再传上去，ECS 只从阿里云 PyPI 镜像装依赖，不需要 git 凭据。

### 4.1 阿里云资源

| 项目 | 值 |
|---|---|
| 系统 | Alibaba Cloud Linux 3，x86_64 |
| 规格 | 2 核 8 GB（`ecs.e-c1m4.large`），磁盘 30 GB |
| 公网 | 固定 EIP |
| 安全组入站 | 8443，来源只填 `snt` 的出口 IP |
| RAM 角色 | vault bucket 的 OSS 只读；需要任务状态时加 `fc:ListTriggers`、`fc:ListAsyncTasks` 和 SLS 读 |

建议加 4 GB swap。查询不溢写磁盘，swap 只用来避免进程被系统杀掉。

### 4.2 本机打包

在仓库根目录：

```bash
make build                                      # dist/app_fortress-*.whl（会先清空 dist/ 和 build/）

grep 'app-fortress-region.git' uv.lock          # 记下 # 后面的 commit
git clone https://github.com/xing-17/app-fortress-region.git /tmp/fortress-region
git -C /tmp/fortress-region checkout <commit>
uv build --wheel --out-dir dist /tmp/fortress-region

uv export --frozen --no-hashes --no-emit-project --no-emit-package app-fortress-region \
  -o dist/requirements.txt

ssh root@<EIP> 'mkdir -p /tmp/fortress-release'
scp dist/*.whl dist/requirements.txt root@<EIP>:/tmp/fortress-release/
```

安全组没有开 22 时，改用 OSS 传文件，用云助手执行命令。

### 4.3 ECS 安装

以 root 执行：

```bash
dnf install -y python3.12 python3.12-pip        # 装不到时用 3.11
useradd --system --create-home --home-dir /opt/fortress --shell /bin/bash fortress
runuser -u fortress -- python3.12 -m venv /opt/fortress/.venv

INDEX=https://mirrors.aliyun.com/pypi/simple/
cd /tmp/fortress-release
runuser -u fortress -- /opt/fortress/.venv/bin/pip install -i "$INDEX" -r requirements.txt
runuser -u fortress -- /opt/fortress/.venv/bin/pip install -i "$INDEX" --no-deps --force-reinstall ./*.whl

install -d -o fortress -g fortress -m 700 /opt/fortress/settings /var/lib/fortress
```

自签证书（SAN 写公网 IP 和 `127.0.0.1`；换 IP 时重做）：

```bash
install -d -m 755 /etc/fortress
openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
  -keyout /etc/fortress/tls.key -out /etc/fortress/tls.crt -subj "/CN=<EIP>" \
  -addext "subjectAltName=IP:<EIP>,IP:127.0.0.1"
chown root:fortress /etc/fortress/tls.key
chmod 640 /etc/fortress/tls.key
```

### 4.4 配置

`/opt/fortress/settings/.env`：

```bash
FORTRESS_NODE_SECRET=<fortress secret 生成，同时写到 snt 的 FORTRESS_YNT_NODE_SECRET>
```

`/opt/fortress/settings/node.yaml`：

```yaml
name: ynt
host: 0.0.0.0
port: 8443
secret: ${FORTRESS_NODE_SECRET}
tls_certfile: /etc/fortress/tls.crt
tls_keyfile: /etc/fortress/tls.key
work_dir: /var/lib/fortress
vaults:
  - name: ynt_cloud
    filesystem: oss
    bucket: <bucket>
    region: cn-shanghai
    in_vpc: true
# tasks:  见 architecture.md 第 5 节；函数要开启异步任务
```

两个文件设为 `600`，属主 `fortress`。

### 4.5 systemd

`/etc/systemd/system/fortress.service`：

```ini
[Unit]
Description=Fortress
After=network-online.target
Wants=network-online.target

[Service]
User=fortress
WorkingDirectory=/opt/fortress
ExecStart=/opt/fortress/.venv/bin/fortress start --setting /opt/fortress/settings/node.yaml
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
MemoryMax=3G

[Install]
WantedBy=multi-user.target
```

```bash
systemctl daemon-reload
systemctl enable --now fortress
journalctl -u fortress -f
```

### 4.6 验证

```bash
# ynt 上
curl --cacert /etc/fortress/tls.crt https://127.0.0.1:8443/health

# snt 上（SECRET 是 ynt 的 node secret）
curl --cacert /opt/fortress/settings/ynt.crt \
  -H "Authorization: Bearer $SECRET" https://<EIP>:8443/internal/status
```

然后在 `snt` 的「Nodes」页确认 `ynt` 可达，并做一次查询。

### 4.7 升级

重做 4.2，在 ECS 上重跑 4.3 里的两条 `pip install`，再 `systemctl restart fortress`。

### 4.8 固定出口 IP（可选）

数据源要求固定 IP 时（如 Tushare），函数计算可以经这台 ECS 上的 squid 出网。squid 与 node 进程无关；它要求 ECS 在线，ECS 故障期间经它的采集会中断。现有的 squid 配置在 `app-ynt-cloud` 的 fortress 模块 `components/deploy/deploy.sh` 里。

## 5. 排错

| 现象 | 处理 |
|---|---|
| 启动时报配置错误 | 按提示修字段；`${NAME}` 要在 `.env` 或环境变量里 |
| `refusing to run as root` | 用服务用户运行 |
| 端口被占用 | 三个端口都要空闲 |
| 节点 `did not answer` | 查安全组、证书 SAN 是否含实际连接的 IP、服务是否运行 |
| 查询报数据集没有 compact | 先用引擎压缩 |

认证类问题见 [auth.md](auth.md) 第 8 节。
