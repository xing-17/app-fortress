# 部署

| 场景 | 节点 | 运行方式 | 入口 |
|---|---|---|---|
| [本机 Mac](#2-本机-mac) | `fnt` | 前台或菜单栏 | 回环；可选 Cloudflare Tunnel |
| [AWS EC2](#3-aws-ec2主节点) | `snt` | 容器（`app-snt-cloud` 模块） | Cloudflare Tunnel，无入站端口 |
| [中国大陆阿里云 ECS](#4-中国大陆阿里云-ecs只读-node) | `ynt` | systemd（`app-ynt-cloud` 模块） | HTTPS 8443，只放行 `snt` |

节点之间的关系见 [cluster.md](cluster.md)。建议先部署 `ynt`，再部署 `snt`，最后配置 `fnt`。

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
    kind: fortress             # fortress | mirror，必填
    filesystem: oss            # local | oss | s3
    bucket: my-bucket          # local 时是目录
    prefix: fortress
    region: cn-shanghai        # oss、s3 必填
    in_vpc: true               # OSS 内网 endpoint
    # identity:                 # 不配则用默认凭据链（如实例角色）；local 不能配
    #   access_key_id: ${VAULT_AK_ID}
    #   access_key_secret: ${VAULT_AK_SECRET}
    #   role_arn: ...           # 可选，在上面的凭据之上扮演角色；external_id 同理
    # endpoint：只用于 S3 兼容服务
    # sources: [tushare]       # 只提供这些 source，默认全部
```

其他可选段：`query`（见 [architecture.md](architecture.md) 第 4 节）、`tasks`（第 5 节）、`machine`、`hub`（见 [cluster.md](cluster.md) 第 3 节）。

**两种 vault**，平级，都要写 `kind`：`fortress` 由引擎写入，node 只读；`mirror` 是上游 vault 的副本，由 node 同步，网页（「Nodes」→ 本节点）上可以看状态和手动 Sync。

- 数据集按 `<vault>.<source>.<dataset>` 访问，多个 vault 可以有同名 source。
- vault 名只能用小写字母、数字、`_`（它直接写在 SQL 里），不能是 SQL 保留字或 `main`、`memory`、`temp`、`system`。
- 每个 vault 要有自己的目录（或 bucket 前缀），不能相同或嵌套。

```yaml
  - name: ynt_mirror
    kind: mirror
    filesystem: local
    bucket: ./local/mirror/ynt   # 首次同步前必须是空的
    tier: compact                # 默认；all 再加上 origin 和运行记录
    sources: [tushare, akshare]  # 可选，只同步和提供这些 source
    every_hours: 24              # 写了就自动同步（含首次），不写只手动
    upstream:
      filesystem: oss
      bucket: ynt-cloud-prod-fortress-ynt
      region: cn-shanghai
      identity:                  # 不配则用默认凭据链
        access_key_id: ${YNT_READER_AK_ID}
        access_key_secret: ${YNT_READER_AK_SECRET}
```

- 上游凭据只需要读权限，建议单独建一个 RAM 用户。
- 自动同步失败后 5 分钟重试，之后间隔翻倍，最长 `every_hours`。
- `kind`、`tier`、`upstream` 和存储里已有的镜像标记不一致时，node 启动失败；改回配置，或删掉镜像目录重新同步。
- 跨公网同步会产生上游的流出流量费用。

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
    kind: fortress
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
- 让 `snt` 汇总本机：在 `app-snt-cloud` 的 `module.yml` 里给 `fnt` 节点配 `api` 和 `secret_env`，部署模块会生成 `fnt-node` 入口、service token 和 `snt` 上的 peer。本机配置不用改。

## 3. AWS EC2（主节点）

由 `app-snt-cloud` 的 fortress 模块部署：`pulumi up` 在本机构建 `linux/amd64` 镜像、推到 ECR，再经 SSM 在实例上用容器运行。实例、bucket、IAM、Cloudflare 隧道和 Access、定时的 Glue 任务都由模块管理。

前置：

- 本机有 Docker、uv，git 凭据能读 `app-fortress` 和 `app-fortress-region`。
- SSM 里已有 SecureString `/fortress/snt/env`，内容是 `NAME=value` 行，至少有 `FORTRESS_YNT_NODE_SECRET` 和 `FORTRESS_FNT_NODE_SECRET`（`fnt` 的 `FORTRESS_NODE_SECRET`）。缺任何一个，`snt` 都会启动失败。
- 环境变量 `CLOUDFLARE_API_TOKEN`。

在 `app-snt-cloud` 根目录：

```bash
make preview P=snt A=prod M=fortress
make deploy P=snt A=prod M=fortress
```

手写的配置只有 `components/setting/instances/snt/node.yaml`，模块补上 `name`、`secret`、bucket、`hub.access`、`web`、`mcp` 和 `peers`（`module.yml` 里的 `remotes` 和带 `secret_env` 的节点）。

镜像和 Glue 用的引擎版本都是 `uv.lock` 锁定的那一个。升级引擎：`uv lock --upgrade-package app-fortress-region`，推送后再部署。

`fnt` 访问 `snt` 需要的值从 `make outputs P=snt A=prod M=fortress SECRETS=1` 里取：`settings/snt/secret`，以及 `cloudflare/access/fortress/snt/client-id`、`client-secret`。

节点上排错（经 SSM Session Manager）：

```bash
sudo docker ps
sudo docker logs --tail 100 fortress
sudo systemctl status cloudflared
```

## 4. 中国大陆阿里云 ECS（只读 node）

由 `app-ynt-cloud` 的 fortress 模块部署：`pulumi up` 在本机拉取 app 和它 `uv.lock` 锁定的引擎，传到 OSS，再经云助手在 ECS 上安装。大陆访问 GitHub 和 PyPI 不稳定，ECS 只从 OSS 取代码、从阿里云 PyPI 镜像装依赖，不需要 git 凭据。

前置：

- 本机有 uv，git 凭据能读 `app-fortress` 和 `app-fortress-region`。
- `platforms/ynt-cloud/modules/fortress/module.env` 里有 `FORTRESS_TUSHARE_KEY`（不进 git）。

在 `app-ynt-cloud` 根目录：

```bash
make preview P=ynt A=prod M=fortress
make deploy P=ynt A=prod M=fortress
```

手写的配置只有 `components/setting/instances/ynt/node.yaml`，模块补上 `name`、`secret`、`port`、bucket 和 `tasks`。

### 4.1 模块管理的内容

| 项目 | 值 |
|---|---|
| ECS | Alibaba Cloud Linux 3，2 核 8 GB，固定 EIP，4 GB swap |
| 服务 | systemd，`MemoryMax=3G`；节点配置在 `/opt/fortress/settings/node.yaml`，工作目录 `/var/lib/fortress` |
| 安全组入站 | 8443，只放行 `snt`；3128 只放行函数 |
| 节点 RAM 角色 | vault bucket 只读，`fc:ListAsyncTasks`，函数日志读 |
| TLS | 自签证书（EIP 和 `127.0.0.1`） |
| 函数计算 | 引擎打成 layer 和代码包；定时器的参数就是引擎事件；全部开启异步任务 |
| squid | `module.yml` 的 `proxy_port`，`null` 则不装，函数直接访问公网 |

### 4.2 `snt` 需要的值

```bash
make outputs P=ynt A=prod M=fortress SECRETS=1
```

`node/ynt/secret` 写到 `snt` 的 `FORTRESS_YNT_NODE_SECRET`，`node/ynt/tls/cert_pem` 写到 `app-snt-cloud` 里 `remotes.ynt.ca_pem`。两者只在新建节点或换 EIP 时变化。

### 4.3 backfill

`fortress-run-tushare-backfill-datasets` 没有定时器，手动异步调用，事件：

```json
{"start_date": "20240101", "end_date": "20240131", "datasets": "delta_stock_dayline"}
```

三个字段都可省略（默认 20150101 到今天，全部 `delta_*`）。按月执行，遇分钟或小时限频会等待重试；停在某月时从该月重新调用。

### 4.4 验证

```bash
# ynt 上
curl --cacert /opt/fortress/tls/node.crt https://127.0.0.1:8443/health
journalctl -u fortress -n 50

# snt 上（SECRET 是 ynt 的 node secret）
curl --cacert ynt.crt -H "Authorization: Bearer $SECRET" https://<EIP>:8443/internal/status
```

然后在 `snt` 的「Nodes」页确认 `ynt` 可达，并做一次查询。

### 4.5 升级

推送 `app-fortress` 后 `make deploy`。升级引擎：在 `app-fortress` 里 `uv lock --upgrade-package app-fortress-region`，推送后再部署，节点和函数用同一个 commit。

### 4.6 固定出口 IP

数据源要求固定 IP 时（如 Tushare），函数计算经这台 ECS 上的 squid 出网。squid 与 node 进程无关；它要求 ECS 在线，ECS 故障期间经它的采集会中断。

## 5. 排错

| 现象 | 处理 |
|---|---|
| 启动时报配置错误 | 按提示修字段；`${NAME}` 要在 `.env` 或环境变量里 |
| `refusing to run as root` | 用服务用户运行 |
| 端口被占用 | 三个端口都要空闲 |
| 节点 `did not answer` | 查安全组、证书 SAN 是否含实际连接的 IP、服务是否运行 |
| 查询报数据集没有 compact | 先用引擎压缩 |

认证类问题见 [auth.md](auth.md) 第 8 节。
