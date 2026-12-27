# Media Hub

一个页面搞定 **找歌、找片、下载、转存** —— 单容器、零框架、无构建步骤。

前端是一份 `web/page.html`（HTML + 手写 CSS + 原生 JavaScript），后端是一份 `app/app.py`（Python 标准库 HTTP 服务），所有交互都在同一个页面里完成，不再需要在 CloudSaver、音乐下载器、网盘客户端之间来回切。

> **维护说明**：这是我自己 NAS 上日常在用的一个小工具，顺手开源出来。功能是按我自己的使用习惯长的，**不承诺长期维护，也不接功能定制**；issue 会看，但不一定有时间修。能跑就先用着，需要改哪里文档里都写了怎么动。

| 浅色 | 深色 |
|---|---|
| ![浅色](assets/light.png) | ![深色](assets/dark.png) |

---

## 文档

仓库按「源码 / 文档 / 截图」分了目录，原来挤在一个 README 里的内容也拆开了，按需要点进去看：

| 文档 | 内容 |
|---|---|
| [功能一览](docs/features.md) | 音乐、影视、下载记录、转存、外观各自能做什么 |
| [快速开始](docs/deploy.md) | 建目录、拉代码、构建、启动，以及日常「只重启不重建」 |
| [docker-compose 逐项说明](docs/docker-compose.md) | 端口、挂载、环境变量每一行为什么这么写 |
| [设置页怎么填](docs/settings.md) | 服务连接、四种下载器、四家网盘、Telegram |
| [支持的网盘](docs/netdisk.md) | 下载能落到哪、转存能存进哪，含实测结论 |
| [HTTP API](docs/api.md) | 接口清单与数据文件 |
| [隐私与安全](docs/security.md) | 隐私清理说明、已知限制 |
| [致谢](docs/thanks.md) | 上游项目与作者 |

## 功能速览

- **音乐**：搜歌走 go-music-dl，结果与本地音乐库比对，标注「本地已有 / 别的版本已有 / 同名已有」，版本词表区分 Live、伴奏、粤语等，不会误判成同一首。
- **影视**：搜片走 pansou，磁力、百度、115、夸克等来源分组展示，勾选决定显示与排序，逐条可下载、转存、查看详情。
- **下载**：磁力 / 直链交给 CloudDrive2、OpenList、qBittorrent、aria2，每条都有 toast 反馈，下过的也能强制重下。
- **转存**：内置引擎，不挂第三方容器，支持夸克 / UC / 115 / 百度，百度支持带提取码的分享。
- **外观**：自动 / 浅色 / 深色，苹果风磨砂玻璃卡片；手机和桌面同一套页面，桌面内容区居中按档放宽。

## 文件结构

```
media-hub/
├── app/                     # 后端：只放 Python 源码
│   ├── app.py               #   HTTP 服务 + 搜索/下载/设置/记录接口
│   ├── transfer.py          #   网盘转存引擎（quark / uc / 115 / baidu）
│   ├── clouddrive_pb2.py    #   CloudDrive2 gRPC 生成物
│   └── clouddrive_pb2_grpc.py
├── web/                     # 前端：只有页面
│   └── page.html            #   单页界面（HTML + CSS + JS 一个文件）
├── docs/                    # 文档
├── assets/                  # README 用到的截图
├── Dockerfile
├── docker-compose.yml
├── LICENSE
└── .gitignore
```

运行时还会多出两个目录，由使用者自己建、不进仓库：`config/`（配置 + 下载记录）、`music/`（音乐落盘）。

## 最短路径

```bash
mkdir -p ~/media-hub/config ~/media-hub/music
git clone https://github.com/LeeT-GT/media-hub.git ~/media-hub
cd ~/media-hub && docker compose up -d --build
# 打开 http://<主机IP>:8099 → 设置页填音乐 / 影视服务地址
```

改完 `app/` 里的 Python 或 `web/page.html` 只需 `docker compose restart`，不用重新构建 —— 详见 [快速开始](docs/deploy.md)。

## 支持范围速查

- 下载落地：**115**（经 CloudDrive2）、OpenList 里挂的驱动、qBittorrent / aria2（落地到本地磁盘）。
- 分享转存：**夸克 / UC / 115 / 百度**（百度是唯一在真实环境验证过的）。
- 天翼、123、迅雷、阿里云盘、PikPak 都还没实现。完整对照见 [支持的网盘](docs/netdisk.md)。

## 致谢

搜索与下载的核心能力来自 [go-music-dl](https://github.com/guohuiyuan/go-music-dl)（作者 guohuiyuan）和 [pansou](https://github.com/fish2018/pansou)（作者 fish2018），网盘挂载与离线下载来自 CloudDrive2。详见 [致谢](docs/thanks.md)。

## License

MIT
