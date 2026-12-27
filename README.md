# Media Hub

一个页面搞定 **找歌、找片、下载、转存** —— 单容器、零框架、无构建步骤。

前端是一份 `web/page.html`（HTML + 手写 CSS + 原生 JavaScript），后端是一份 `app/app.py`（Python 标准库 HTTP 服务），所有交互都在同一个页面里完成，不再需要在 CloudSaver、音乐下载器、网盘客户端之间来回切。

| 浅色 | 深色 |
|---|---|
| ![浅色](assets/light.png) | ![深色](assets/dark.png) |

> **维护说明**：这是我自己 NAS 上日常在用的一个小工具，顺手开源出来。功能是按我自己的使用习惯长的，**不承诺长期维护，也不接功能定制**；issue 会看，但不一定有时间修。能跑就先用着，要改哪里下面都写了怎么动。

---

## 功能速览

- **音乐**：搜歌走 go-music-dl，结果与本地音乐库比对，标「本地已有 / 别的版本已有 / 同名已有」，版本词表区分 Live、伴奏、粤语等，不会误判成同一首。
- **播放**：本地库和在线结果都能直接听，不用另开播放器。底部浮动小卡片（不遮内容），支持拖进度、上一首/下一首、同步歌词滚动、封面自动补齐；本地曲目可删到回收站。
- **影视**：搜片走 pansou，磁力、百度、115、夸克等来源分组展示，勾选决定显示与排序，逐条可下载、转存、看详情。
- **下载**：磁力 / 直链交给 CloudDrive2、OpenList、qBittorrent、aria2，每条都有 toast 反馈，下过的也能强制重下。
- **转存**：内置引擎，不挂第三方容器，支持夸克 / UC / 115 / 百度，百度支持带提取码的分享。
- **外观**：自动 / 浅色 / 深色，苹果风磨砂玻璃卡片；手机和桌面同一套页面，桌面内容区居中按档放宽。

## 文件结构

```
media-hub/
├── app/                     # 后端：只放 Python
│   ├── app.py               #   HTTP 服务 + 搜索/下载/设置/记录接口
│   ├── transfer.py          #   网盘转存引擎（quark / uc / 115 / baidu）
│   ├── clouddrive_pb2.py    #   CloudDrive2 gRPC 生成物
│   └── clouddrive_pb2_grpc.py
├── web/                     # 前端
│   └── page.html            #   单页界面（HTML + CSS + JS 一个文件）
├── docs/                    # 分主题说明（部署、接口、设置、网盘…）
├── assets/                  # README 用到的截图
├── Dockerfile
├── docker-compose.yml
├── LICENSE
└── .gitignore
```

构建只用到 `app/`、`web/`、`Dockerfile`、`docker-compose.yml` 这四样，其他都是说明和截图。运行时还会多出两个目录，由使用者自己建、不进仓库：`config/`（配置 + 下载记录）、`music/`（音乐落盘）。

## 快速开始

前置：一台装了 Docker / Docker Compose 的 Linux 主机。下面三个服务是**可选依赖**，不装也能跑，只是对应功能空着——go-music-dl（音乐搜索，8088）、pansou（影视搜索，7080）、CloudDrive2（网盘挂载 + 离线下载，19798）。

```bash
mkdir -p ~/media-hub/config ~/media-hub/music
cd ~/media-hub
# 把 app/ web/ 和 Dockerfile、docker-compose.yml 放到这个目录
docker compose up -d --build
```

首次构建会装 `grpcio` 和 `protobuf`，大约 1～3 分钟。起来后浏览器打开 `http://<主机IP>:8099`，进设置页填音乐 / 影视服务地址即可。

## docker-compose.yml 逐项说明

```yaml
services:
  media-hub:
    build: .                      # 用当前目录的 Dockerfile 构建（会 COPY app/ 和 web/ 进镜像）
    container_name: media-hub     # 容器名，restart / logs 都靠它
    restart: unless-stopped       # 开机、崩溃自动拉起；手动 stop 的不会自动起
    ports:
      - "8099:8080"               # 左边主机端口（可改），右边容器内固定 8080
    environment:
      - TZ=Asia/Shanghai
      - PAGE_PATH=/web/page.html  # 容器内页面位置；Dockerfile 里已设，这里写一遍更直观
      - MUSIC_BASE=http://127.0.0.1:8088    # 也可以在设置页里改，设置页优先
      - PANSOU_BASE=http://127.0.0.1:7080
      - MUSIC_DIR=/music
      - CONFIG_PATH=/config/config.json
    volumes:
      - ./config:/config          # 配置 + 下载记录，必须持久化
      - ./music:/music            # 音乐落盘目录：改成你自己的音乐库路径
      - ./app:/app                # 后端 Python 源码
      - ./web:/web                # 前端 page.html
```

几个容易搞错的点：

- **端口**：容器里固定监听 8080，8099 只是主机侧映射。想换只改左边，比如 `"18099:8080"`，容器不用动。
- **为什么 `./app` 和 `./web` 都要挂**：镜像里已经 `COPY` 过了，但挂载后容器跑的是你目录里的文件，改完 `docker compose restart` 几秒就生效，不用 `--build`。不想挂载就注释掉这两行，改成每次重新构建。
- **两个目录要保持分开**：`app/` 只放 Python，`web/` 只放页面。容器里 `app.py` 在 `/app`、`page.html` 在 `/web`，`app.py` 按「同目录 → `../web` → `PAGE_PATH` → `/web` → `/app`」的顺序找页面，分开也不会 404。
- **`./config` 里有什么**：`config.json`（全部设置，含网盘 Cookie，明文存储）和 `downloads.json`（下载历史）。这两个文件不要提交到仓库，`.gitignore` 已排除。
- **`./music` 要按你的实际音乐库改**：`MUSIC_DIR=/music` 是容器内路径，主机侧 `./music` 换成真实目录，比如 `/volume1/music` 或 `/mnt/media/音乐`。这个目录同时用于「本地已有」比对、本地库列表和下载落盘；页面里删歌是把文件移到该目录下的 `.trash`，想彻底清掉就手动删这个子目录。

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `MUSIC_BASE` | `http://127.0.0.1:8088` | 音乐服务地址。设置页里填了就以设置页为准 |
| `PANSOU_BASE` | `http://127.0.0.1:7080` | 影视搜索服务地址。同上，设置页优先 |
| `MUSIC_DIR` | `/music` | 容器内音乐目录 |
| `CONFIG_PATH` | `/config/config.json` | 配置文件路径 |
| `PAGE_PATH` | `/web/page.html` | 前端页面路径 |
| `TZ` | `Asia/Shanghai` | 时区，影响下载记录里显示的时间 |

「设置页优先」的实现：取值函数先读设置项，取不到才回落到环境变量，所以改环境变量不会覆盖掉页面上已保存的值。

## 日常维护：改代码只重启不重建

```bash
# 改完 app/*.py 或 web/page.html 之后
docker compose restart

docker compose logs -f media-hub   # 看日志
docker compose down                # 停掉并移除容器（config 和 music 不会丢）
```

只有三种情况需要 `docker compose up -d --build` 重新构建：改了 `Dockerfile`、新增了 Python 依赖、你注释掉了 `./app`、`./web` 这两行挂载。

## 音乐播放与本地库

音乐页上方是两个分段：**在线搜索**（走 go-music-dl）和 **本地库**（直接读 `MUSIC_DIR`）。

- **本地库**：列出所有音频文件，读文件里的歌名、歌手、专辑；行内三个正圆按钮——播放、删除、以及右侧试听。点歌名或副标题那一整块会展开完整信息（歌手 / 专辑 / 文件名 / 大小 / 是否有歌词），再点一次收起，行高默认统一。
- **删除**：只移动，不真删——文件挪到 `MUSIC_DIR/.trash`，误删可以从挂载目录里拿回来。
- **在线搜索**：结果行可以直接试听（不落盘，代理 go-music-dl 的取流地址，进度条可拖），满意再点下载。
- **播放面板**：底部浮动小卡片，不是整屏，右上角 `⌄` 或向下滑都能收起；收起后是一条迷你条，副标题位置滚动显示当前歌词行。
- **歌词**：优先读同名 `.lrc`，没有就按「歌名 + 歌手 + 时长」去公开接口找带时间轴的同步歌词；找不到就只放封面。
- **封面**：先用音频文件内嵌的封面（mp3 / m4a 的 APIC）；没有的话按「歌名 + 歌手」去 QQ 音乐取专辑封面，缓存在 `/config/covers`；再找不到才用彩色首字占位图（按歌名取一个固定色，同一首每次颜色一致）。
- **上一首 / 下一首**：按来源工作——本地库播放时切本地库，在线试听时切当前这组搜索结果；没有可切对象时按钮置灰。

## 设置页怎么填

- **服务连接**：音乐服务地址（go-music-dl）、影视搜索地址（pansou），填完点保存，下面的「测试连接」会真发一次请求。
- **下载器**：四张并列卡（CloudDrive2 / OpenList / qBittorrent / aria2），每张都有保存、测试连接、设为默认、删除；默认项全局唯一，删默认会自动补一个。CD2 填地址 + 账号密码 + 网盘目标路径（如 `/115/云下载`）。
- **网盘转存**：夸克 / UC / 115 粘贴登录后的整段 Cookie；百度必须整段 Cookie 且含 `BDUSS=`（只填账号密码不行），取法：登录 pan.baidu.com → F12 → Network → 任一请求 → 复制整段 Cookie。目标目录填转存进哪个文件夹，如 `/影视分享`。
- **Telegram（可选）**：Bot Token 找 `@BotFather` 发 `/newbot` 拿；Chat ID 给 `@userinfobot` 发任意消息即可看到。
- **顺序**：影视下载 / 转存 / 顺序三段切换，第三段决定搜索结果里各来源分组的显示与先后，勾上的才显示，勾选顺序即排列顺序。

## 支持的网盘

| 链路 | 支持 |
|---|---|
| 下载落地 | **115**（经 CloudDrive2 离线；实测 115 `canOfflineDownload=True`、`canAddShareLink=False`，百度 / 天翼 / 阿里云盘 Open / 小雅都返回 False）、OpenList 里挂的驱动、qBittorrent / aria2（落地到本地磁盘） |
| 分享转存 | **夸克 / UC / 115 / 百度**，百度是唯一在真实环境验证过的；天翼、123、迅雷、阿里云盘、PikPak 未实现 |

要新增一家转存，就在 `app/transfer.py` 里照着 `baidu_save` 写一个 save 函数，再注册进 `PROVIDERS`。

## 隐私与安全

- 仓库里没有任何真实内网地址、账号、Cookie、Token；示例地址一律写 `127.0.0.1`，路径用相对路径。
- 真实凭据只存在你机器上的 `/config/config.json`。
- 本服务**没有登录鉴权**，只在内网用没问题；要暴露到公网请自己加反向代理 + 认证，别直接把 8099 映射出去。
- 网盘 Cookie 等同账号登录态，泄露了请立刻退出登录使其失效。

## 已知限制

- 夸克 / UC / 115 的转存逻辑写好了，但作者只在百度上做过真实验证，报错先看 Cookie 是否完整。
- 音乐封面：先读文件内嵌封面，没有就去 QQ 音乐按歌名 + 歌手补专辑封面（只在页面显示，不会写回音频文件，所以 Emby 等外部播放器看到的仍是文件里原来的标签）；在线稳不住时最后退化成彩色首字占位图。
- 下载记录按「歌手|歌名|版本」做键，改命名规则后旧记录可能对不上。
- 只在作者自己的一台飞牛 fnOS NAS 上跑过，没做多平台兼容测试，换环境出问题先看日志。

## 致谢

搜索与下载的核心能力来自这两个开源项目，特别感谢两位作者：

- [go-music-dl](https://github.com/guohuiyuan/go-music-dl) —— 作者 **guohuiyuan**。音乐页的搜索、试听、下载全部走它的 HTTP 接口。
- [pansou](https://github.com/fish2018/pansou) —— 作者 **fish2018**。影视页的所有结果都来自它的搜索 API。

也感谢 CloudDrive2 提供的网盘挂载与 115 离线下载，以及 grpcio / protobuf 这两个 gRPC 依赖。

觉得好用的话，功劳主要在上面几位；上游接口一改，本项目对应功能也会跟着变。不保证跟进上游改动，也不一定有时间修 issue——不合适的地方欢迎 fork 自己改。

## License

MIT
