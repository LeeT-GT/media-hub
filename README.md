# Media Hub

一个页面搞定 **找歌、找片、下载、转存** —— 单容器、零框架、无构建步骤。

前端是一份 `page.html`（HTML + 手写 CSS + 原生 JavaScript），后端是一份 `app.py`（Python 标准库 HTTP 服务），所有交互都在同一个页面里完成，不再需要在 CloudSaver、音乐下载器、网盘客户端之间来回切。

> **维护说明**：这是我自己 NAS 上日常在用的一个小工具，顺手开源出来。功能是按我自己的使用习惯长的，**不承诺长期维护，也不接功能定制**；issue 会看，但不一定有时间修。能跑就先用着，需要改哪里 README 里都写了怎么动。

| 浅色 | 深色 |
|---|---|
| ![浅色](light.png) | ![深色](dark.png) |

---

## 目录

- [它能做什么](#它能做什么)
- [支持的网盘](#支持的网盘)
- [文件结构](#文件结构)
- [快速开始](#快速开始)
- [docker-compose.yml 逐项说明](#docker-composeyml-逐项说明)
- [日常维护：改代码只重启不重建](#日常维护改代码只重启不重建)
- [环境变量](#环境变量)
- [设置页怎么填](#设置页怎么填)
- [CloudDrive2 与 115 离线下载](#clouddrive2-与-115-离线下载)
- [HTTP API](#http-api)
- [数据文件](#数据文件)
- [隐私与安全](#隐私与安全)
- [已知限制](#已知限制)
- [致谢](#致谢)

---

## 它能做什么

**音乐**
- 搜索走 go-music-dl（可自建），按音源权重排序，酷狗这类缺 Cookie 的源自动降权、自动换源。
- 和你的本地音乐目录做比对，每条结果打标：`本地已有` / `别的版本已有` / `同名已有`。版本识别靠版本词表（Live、现场、伴奏、remix、粤语、男声、8D……），不同版本不会被误判成同一首。
- 下载完成的文件落到 `/music`，命名沿用「歌手 - 歌名」。
- 已下过的照样能点「重新下载」，不会因为打了标就锁死。

**影视**
- 搜索走 pansou（可自建），结果按来源分组（磁力、百度、115、阿里云盘……）。
- 每个分组可勾选显示、按勾选顺序排列；不勾的组直接不出现在结果里。
- 每行可执行：磁力/直链下载、转存到网盘、打开原始分享页、展开详情（简介、大小、种子链接一键复制）。
- 下载记录里的条目会自动打上 `已下载 MM-DD`；目标网盘目录里已有的打 `已在网盘`，避免重复搬。

**下载记录**
- 音乐和影视分别留档，最多各 200 条，去重后置顶。
- 下载页单独有一块「下载记录」，可单条删除或一键清空。
- 每次点击都有 toast 反馈：「已开始下载」「强制重新下载」「已下过，强制重新提交」「没提交成功：原因」。

**转存（内置引擎，不挂第三方容器）**
- 支持夸克、UC、115、百度。
- 百度支持带提取码的分享链接（验码后会自动带上 `BDCLND` 密钥继续请求，这是最容易踩的坑）。
- 大文件分享会自动遍历目录，保留原有结构。

**外观**
- 自动 / 浅色 / 深色三选一，选完记在这台设备上，不跟随系统也行。
- 苹果风玻璃质感，卡片保持高不透明度 + 磨砂，暗色下也不透字。
- 手机和桌面同一套页面，桌面端内容区随窗口分档放宽并居中。

---

## 支持的网盘

分两条链路，能力不一样，别混：

### 下载：磁力 / 直链最后落到哪

| 下载器 | 能落地的网盘 | 说明 |
|---|---|---|
| **CloudDrive2** | **只有 115** | 实测 115 的 `canOfflineDownload=True`、`canAddShareLink=False`；百度、天翼、阿里云盘 Open、小雅在当前 CD2 版本都返回 False。所以这条路只做「磁力 → 115 离线」，做不了分享链接转存（那部分归 `transfer.py`） |
| **OpenList** | 看你在 OpenList 里挂了哪些驱动 | 代码按 115 / PikPak / 迅雷 / 夸克 / qBittorrent / aria2 / Transmission 探测离线下载能力 |
| **qBittorrent** | 本地磁盘，不是网盘 | BT 种子 / 直链 |
| **aria2** | 本地磁盘，不是网盘 | 直链 / 磁力，取决于 aria2 自己的配置 |

想让下载落到 115 以外的网盘，只有两条路：在 OpenList 里挂对应驱动，或者换 CloudDrive2 的版本看它是否支持（当前版本不支持）。

### 转存：别人的分享能存进哪个网盘

| 网盘 | 状态 | 需要什么 |
|---|---|---|
| **百度网盘** | 已实现，且是唯一在本项目里实测通过的 | 整段 Cookie，里面必须有 `BDUSS=`；支持带提取码的分享，验码后会拿新的 `BDCLND` 密钥继续请求 |
| **夸克网盘** | 已实现，未实测 | 登录后的整段 Cookie；支持提取码 |
| **UC 网盘** | 已实现，未实测 | 与夸克同一套接口，整段 Cookie；支持提取码 |
| **115 网盘** | 已实现，未实测 | 登录后的整段 Cookie；支持提取码 |
| 天翼、123、迅雷、阿里云盘、PikPak、移动云盘 | **未实现** | pansou 能搜到、结果里也会展示，但点「转存」会提示暂不支持 |

要新增一家，就在 `transfer.py` 里照着 `baidu_save` 写一个 save 函数，再注册进文件末尾的 `PROVIDERS`。

---

## 文件结构

```
media-hub/
├── app.py                 # 全部后端：HTTP 服务、搜索、下载、转存、历史、配置
├── page.html              # 全部前端：结构 + 样式 + 交互，单文件
├── transfer.py            # 网盘转存引擎（夸克/UC/115/百度），零第三方依赖
├── Dockerfile             # python:3.12-slim + grpcio / protobuf
├── docker-compose.yml     # 单容器编排
├── clouddrive_pb2.py      # 由 clouddrive.proto 生成的 gRPC 桩（调用 CloudDrive2 用）
├── clouddrive_pb2_grpc.py
├── README.md              # 本文档
├── LICENSE                # MIT
├── .gitignore             # 排除 config/、music/、downloads.json
├── light.png              # 界面截图（浅色）
└── dark.png               # 界面截图（深色）
```

> 两个 `clouddrive_pb2*.py` 是 protobuf 生成物，仓库里直接附带，省得每个人自己装 `grpcio-tools` 重新生成。想自己生成见[这一节](#clouddrive2-与-115-离线下载)。

---

## 快速开始

### 前置

- 一台装了 Docker / Docker Compose 的 Linux 主机（NAS、软路由、小主机都行）。
- 下面三个服务是「可选的依赖」，不装也能跑，只是对应功能空着：

| 服务 | 用来做什么 | 不装会怎样 |
|---|---|---|
| go-music-dl | 音乐搜索 + 音频下载 | 音乐页搜不到东西 |
| pansou | 影视/网盘资源搜索 | 影视页搜不到东西 |
| CloudDrive2 | 挂载 115 等网盘、提交离线下载 | 磁力下不了、网盘比对失效 |

### 1. 建目录

```bash
mkdir -p ~/media-hub/config
mkdir -p ~/media-hub/music      # 音乐落盘目录，按自己习惯改
cd ~/media-hub
```

### 2. 放文件

把本仓库的 `app.py`、`page.html`、`transfer.py`、`Dockerfile`、`docker-compose.yml`、`clouddrive_pb2.py`、`clouddrive_pb2_grpc.py` 全部放进 `~/media-hub/`。

### 3. 构建并启动

```bash
docker compose up -d --build
```

首次构建会装 `grpcio` 和 `protobuf`，大约 1～3 分钟。起来后浏览器打开：

```
http://<主机IP>:8099
```

### 4. 进设置页填地址

右上角设置 → 服务连接，填音乐服务地址和影视搜索地址，点保存（立刻生效，不用重启）。下载器和网盘转存在下面的卡片里按需填。

---

## docker-compose.yml 逐项说明

```yaml
services:
  media-hub:
    build: .                      # 用当前目录的 Dockerfile 构建镜像
    container_name: media-hub     # 容器名，后面 restart / logs 都靠它
    restart: unless-stopped       # 开机、崩溃自动拉起；你手动 stop 的不会自动起
    ports:
      - "8099:8080"               # 左边是主机端口（可改），右边是容器内固定 8080
    environment:
      - TZ=Asia/Shanghai
      - MUSIC_BASE=http://127.0.0.1:8088    # 也可以在设置页里改，设置页优先
      - PANSOU_BASE=http://127.0.0.1:7080
      - MUSIC_DIR=/music
      - CONFIG_PATH=/config/config.json
    volumes:
      - ./config:/config          # 配置 + 下载记录，必须持久化
      - ./music:/music            # 音乐落盘目录：改成你自己的音乐库路径
      - ./:/app                   # 源码挂进容器，改完 restart 就生效，不用重建
```

几个容易搞错的点：

**为什么端口是 8099:8080**
容器里的服务固定监听 8080，8099 只是主机侧映射。想换端口只改左边，比如 `"18099:8080"`，容器不用动。

**为什么要把 `./:/app` 挂进去**
镜像里已经 COPY 了一份源码，但挂载后容器跑的是你目录里的文件。这样改 `page.html` 只需要 `docker compose restart`，几秒就生效；不挂载的话每次改代码都得 `--build` 重新构建。生产用不想挂载也可以注释掉这行，改成重新 build。

**`./config` 里有什么**
- `config.json`：所有设置（下载器、网盘 Cookie、Telegram、分组顺序……）
- `downloads.json`：下载历史

这两个文件**不要提交到仓库**，`.gitignore` 已经排除。

**`./music` 要按你的实际音乐库改**
`MUSIC_DIR=/music` 是容器内路径，主机侧 `./music` 换成你真实的音乐目录，比如 `/volume1/music` 或 `/mnt/media/音乐`。这个目录同时用来做「本地已有」的比对和下载落盘。

**和宿主机上其它服务怎么通信**
`MUSIC_BASE`、`PANSOU_BASE`、CloudDrive2 的 gRPC 端口都填宿主机的地址 + 端口。如果那些服务也在 compose 里、且和本服务同一个网络，可以改成服务名（如 `http://music-dl:8088`）并加 `networks`。

---

## 日常维护：改代码只重启不重建

因为源码是挂载进容器的：

```bash
# 改完 app.py / page.html / transfer.py 之后
docker compose restart
```

只有三种情况需要重新构建：

1. 改了 `Dockerfile`（比如升级 grpcio 版本）
2. 新增了 Python 依赖
3. 你注释掉了 `./:/app` 这行挂载

```bash
docker compose up -d --build     # 重新构建并替换容器
docker compose logs -f media-hub # 看日志
docker compose down              # 停掉并移除容器（config 和 music 不会丢）
```

---

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `MUSIC_BASE` | `http://127.0.0.1:8088` | 音乐服务地址。设置页里填了就以设置页为准 |
| `PANSOU_BASE` | `http://127.0.0.1:7080` | 影视搜索服务地址。同上，设置页优先 |
| `MUSIC_DIR` | `/music` | 容器内音乐目录 |
| `CONFIG_PATH` | `/config/config.json` | 配置文件路径 |
| `TZ` | `Asia/Shanghai` | 时区，影响下载记录里显示的时间 |

「设置页优先」的实现方式：`app.py` 里的取值函数读设置项，取不到才回落到环境变量，所以你改环境变量不会覆盖掉页面上已经保存的值。

---

## 设置页怎么填

**外观**：自动 / 浅色 / 深色，存在浏览器 `localStorage`（键名 `mh_theme`），换设备要重选。

**服务连接**
- 音乐服务地址：go-music-dl 的地址，搜歌、下歌都走它。示例 `http://你的主机IP:8088`
- 影视搜索地址：pansou 的地址，搜片、找磁力/网盘链接走它。示例 `http://你的主机IP:7080`
- 两个都填上再点保存。下面的「测试连接」会真的发一次请求，通过才提示成功。

**下载器**：四张卡并列（CloudDrive2 / OpenList / qBittorrent / aria2），每张卡都有完整的保存、测试连接、设为默认、删除四个按钮。默认项全局唯一，删除默认会自动补一个。

- CloudDrive2：地址 + 你登录 CD2 的账号密码 + 目标路径（网盘里的目录，如 `/115/云下载`）。磁力和 115 离线都靠它。
- OpenList：地址 + 管理员账号密码 + 目标路径。
- qBittorrent：WebUI 地址 + 账号密码 + 本地保存路径。
- aria2：RPC 地址 + token。

**网盘转存**：夸克 / UC / 115 / 百度。

- 夸克、UC、115：粘贴登录后的 Cookie。
- 百度：必须整段 Cookie，里面要有 `BDUSS=`（只填账号密码不行）。取法：浏览器登录 pan.baidu.com → F12 → Network → 任一请求 → 复制整段 Cookie。
- 目标目录：转存进哪个文件夹，如 `/影视分享`。

**Telegram 机器人**（可选）
- Bot Token：Telegram 里找 `@BotFather`，发 `/newbot` 按提示创建后拿到。
- Chat ID：给 `@userinfobot` 发任意消息即可看到。

**影视下载、转存与顺序**
三段切换：下载器 / 转存 / 顺序。第三段决定影视搜索结果里各来源分组的显示与先后 —— 勾上的才显示，勾选顺序即排列顺序。

---

## CloudDrive2 与 115 离线下载

`app.py` 通过 gRPC 调用 CloudDrive2（默认端口 19798）来列目录和提交离线任务。做了降级处理：`grpcio` 导入失败或连不上时，`CD2_READY=False`，相关按钮提示去设置页配下载器，其他功能照常。

几个实测结论：

- 115 的 `canOfflineDownload=True` 且 `canAddShareLink=False`，所以 CD2 这条路只能做「磁力 → 115 离线」，做不了分享链接转存（那部分走内置的 `transfer.py`）。
- 百度、天翼、阿里云盘 Open、小雅在当前 CD2 版本下都返回 False。
- 列目录用的是流式 RPC（`ListSubFileRequest` → `SubFilesReply`），必须在 channel 关闭前把流读完，否则会 `CANCELLED: Channel closed!`。

**自己重新生成 gRPC 桩**

```bash
pip install grpcio-tools==1.86.1 protobuf==7.37.1
python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. clouddrive.proto
```

版本要和 `Dockerfile` 里固定的版本一致，`clouddrive.proto` 从 CloudDrive2 的发布包或源码里取。版本不一致时运行时会出现 protobuf 版本校验报错。

---

## HTTP API

服务没有鉴权，接口都是本机 JSON。

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/status` | 各服务连通状态，给顶栏三个圆点用 |
| GET / POST | `/api/settings` | 读 / 写 Telegram 等基础设置 |
| GET / POST | `/api/conn` | 读 / 写服务连接地址 |
| POST | `/api/conn/test` | 测试音乐/影视服务连通 |
| GET / POST | `/api/targets` | 下载器列表的增删改、设为默认 |
| GET | `/api/search?q=&type=music\|video` | 搜索，返回带 `local` / `lmatch` / `done` / `cloud` 标记的条目 |
| GET | `/api/tasks` | 下载任务状态 |
| POST | `/api/dl/music` | 下载单曲 |
| POST | `/api/dl/video` | 提交影视下载 |
| POST | `/api/dl/save` | 转存到网盘 |
| GET | `/api/pans` | 各网盘的配置状态（不含 Cookie 原文） |
| POST | `/api/pans/save` | 保存网盘 Cookie 与目标目录 |
| GET / POST | `/api/vorder` | 影视来源分组的顺序与隐藏 |
| GET | `/api/history` | 下载记录 |
| POST | `/api/history` | 清空或删除单条 |

示例：

```bash
curl "http://localhost:8099/api/search?q=忘情水&type=music"
curl -X POST http://localhost:8099/api/history -H 'Content-Type: application/json' -d '{"action":"clear"}'
```

---

## 数据文件

| 路径 | 内容 | 说明 |
|---|---|---|
| `/config/config.json` | 全部设置 | 含网盘 Cookie，明文存储，注意宿主目录权限 |
| `/config/downloads.json` | 音乐/影视下载记录 | 各最多 200 条，去重前置 |

两个文件不进仓库。

---

## 隐私与安全

- 仓库里**没有**任何真实内网地址、账号、Cookie、Token。所有示例地址一律写成 `127.0.0.1`，路径写成相对路径。
- 真实凭据只存在你自己机器上的 `/config/config.json`。
- 本服务**没有登录鉴权**。只在内网用没问题；要暴露到公网，请自己在前面加反向代理 + 认证，别直接把 8099 端口映射出去。
- 网盘 Cookie 等同于账号登录态，泄露了请立刻退出登录使其失效。

---

## 已知限制

- 转存的网盘范围见上面「支持的网盘」一节：只有夸克、UC、115、百度四家，天翼、123、迅雷只是接口白名单里预留了。
- 夸克 / UC / 115 的转存逻辑写好了，但作者只在百度上做过真实环境验证；另外两家如果报错，优先看 Cookie 是否完整。
- 音乐封面依赖上游服务返回，多数拿不到，会显示占位灰块。
- 下载记录按「歌手|歌名|版本」做键，改了命名规则后旧记录可能对不上。
- 115 离线配额在 CD2 里是独立的，提交失败先看配额是否用完。
- 只在作者自己的一台飞牛 fnOS NAS 上跑过，没有做多平台、多版本兼容性测试；换环境出问题先看日志。

---

## 致谢

Media Hub 自己只做了「把几件事拼到一个页面里」这一层——搜歌、搜片、下载、落地这些真本事，都是下面这些开源项目给的。

特别感谢两位：

- **[go-music-dl](https://github.com/guohuiyuan/go-music-dl)** —— 作者 **guohuiyuan**。音乐页的搜索、试听、下载全部走它的 HTTP 接口；多平台聚合、多源并发、缺 Cookie 自动降权换源这些细节，都是它做好的，本项目只是调用方。
- **[pansou](https://github.com/fish2018/pansou)** —— 作者 **fish2018**。影视页的所有结果都来自它的搜索 API；TG 频道 + 插件并发搜索、网盘类型自动分类、按新鲜度和优先词智能排序，这些能力让「一个关键词搜全网盘」成为可能。

也感谢：

- **CloudDrive2** —— 网盘挂载与 115 离线下载。磁力链接最终能落地成文件，靠的是它的 gRPC 接口。
- **grpcio / protobuf** —— CloudDrive2 客户端就是这两个库加一份 `clouddrive.proto` 生成的桩代码。

如果你觉得这个项目好用，功劳主要在上面几位；上游接口一改，本项目对应功能也会跟着变。这个仓库只是把我自己那套配置顺手放出来，不保证跟进上游改动，也不一定有时间修 issue——不合适的地方欢迎 fork 自己改。

---

## License

MIT
