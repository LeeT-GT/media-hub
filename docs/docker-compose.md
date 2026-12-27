[← 返回 README](../README.md)

# docker-compose.yml 逐项说明

```yaml
services:
  media-hub:
    build: .                      # 用当前目录的 Dockerfile 构建镜像（COPY app/ 进镜像）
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
      - ./app:/app                # 源码目录挂进容器，改完 restart 就生效，不用重建
```

几个容易搞错的点：

## 为什么端口是 8099:8080

容器里的服务固定监听 8080，8099 只是主机侧映射。想换端口只改左边，比如 `"18099:8080"`，容器不用动。

## 为什么要把 `./app:/app` 挂进去

镜像里已经 `COPY app/` 了一份源码，但挂载后容器跑的是你目录里的文件。这样改 `page.html` 只需要 `docker compose restart`，几秒就生效；不挂载的话每次改代码都得 `--build` 重新构建。生产用不想挂载也可以注释掉这行，改成重新 build。

> 注意挂的是 `./app` 而不是 `./`：源码都在 `app/` 目录里，`app.py` 用 `dirname(__file__)` 找同目录的 `page.html`，两者必须一起进 `/app`。

## `./config` 里有什么

- `config.json`：所有设置（下载器、网盘 Cookie、Telegram、分组顺序……）
- `downloads.json`：下载历史

这两个文件**不要提交到仓库**，`.gitignore` 已经排除。

## `./music` 要按你的实际音乐库改

`MUSIC_DIR=/music` 是容器内路径，主机侧 `./music` 换成你真实的音乐目录，比如 `/volume1/music` 或 `/mnt/media/音乐`。这个目录同时用来做「本地已有」的比对和下载落盘。

## 和宿主机上其它服务怎么通信

`MUSIC_BASE`、`PANSOU_BASE`、CloudDrive2 的 gRPC 端口都填宿主机的地址 + 端口。如果那些服务也在 compose 里、且和本服务同一个网络，可以改成服务名（如 `http://music-dl:8088`）并加 `networks`。
