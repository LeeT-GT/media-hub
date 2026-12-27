[← 返回 README](../README.md)

# 快速开始

## 前置

- 一台装了 Docker / Docker Compose 的 Linux 主机（NAS、软路由、小主机都行）。
- 下面三个服务是「可选的依赖」，不装也能跑，只是对应功能空着：

| 服务 | 用来做什么 | 不装会怎样 |
|---|---|---|
| go-music-dl | 音乐搜索 + 音频下载 | 音乐页搜不到东西 |
| pansou | 影视/网盘资源搜索 | 影视页搜不到东西 |
| CloudDrive2 | 挂载 115 等网盘、提交离线下载 | 磁力下不了、网盘比对失效 |

## 1. 建目录

```bash
mkdir -p ~/media-hub/config
mkdir -p ~/media-hub/music      # 音乐落盘目录，按自己习惯改
cd ~/media-hub
```

## 2. 拉代码

把整个仓库放到 `~/media-hub/`，**保持目录结构不要拆平**：

```bash
git clone https://github.com/LeeT-GT/media-hub.git ~/media-hub
```

或者下载 zip 解压到 `~/media-hub/`。放好之后应该是这样：

```
~/media-hub/
├── Dockerfile
├── docker-compose.yml
├── app/                 # 后端：只有 Python（app.py / transfer.py / clouddrive_pb2*.py）
├── web/                 # 前端：只有 page.html
├── docs/                # 文档
├── assets/              # 截图
├── config/              # 你新建的，放配置和下载记录
└── music/               # 你新建的，音乐落盘目录
```

> `config/` 和 `music/` 是第一步自己建的，不在仓库里；`config/`、`music/` 以及 `config.json`、`downloads.json` 都已在 `.gitignore` 中排除。

## 3. 构建并启动

```bash
docker compose up -d --build
```

首次构建会装 `grpcio` 和 `protobuf`，大约 1～3 分钟。起来后浏览器打开：

```
http://<主机IP>:8099
```

## 4. 进设置页填地址

右上角设置 → 服务连接，填音乐服务地址和影视搜索地址，点保存（立刻生效，不用重启）。下载器和网盘转存在下面的卡片里按需填。

逐项怎么填见 [设置页怎么填](settings.md)。

---

# 日常维护：改代码只重启不重建

因为源码目录和页面目录都是挂载进容器的（`./app:/app`、`./web:/web`）：

```bash
# 改完 app/*.py 或 web/page.html 之后
docker compose restart
```

只有三种情况需要重新构建：

1. 改了 `Dockerfile`（比如升级 grpcio 版本）
2. 新增了 Python 依赖
3. 你注释掉了 `./app:/app`、`./web:/web` 这两行挂载

```bash
docker compose up -d --build     # 重新构建并替换容器
docker compose logs -f media-hub # 看日志
docker compose down              # 停掉并移除容器（config 和 music 不会丢）
```

---

# 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `MUSIC_BASE` | `http://127.0.0.1:8088` | 音乐服务地址。设置页里填了就以设置页为准 |
| `PANSOU_BASE` | `http://127.0.0.1:7080` | 影视搜索服务地址。同上，设置页优先 |
| `MUSIC_DIR` | `/music` | 容器内音乐目录 |
| `CONFIG_PATH` | `/config/config.json` | 配置文件路径 |
| `TZ` | `Asia/Shanghai` | 时区，影响下载记录里显示的时间 |

「设置页优先」的实现方式：`app.py` 里的取值函数读设置项，取不到才回落到环境变量，所以你改环境变量不会覆盖掉页面上已经保存的值。
