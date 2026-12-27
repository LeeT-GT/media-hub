[← 返回 README](../README.md)

# HTTP API

服务没有鉴权，接口都是本机 JSON。

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/status` | 各服务连通状态，给顶栏三个圆点用 |
| GET / POST | `/api/settings` | 读 / 写 Telegram 等基础设置 |
| GET / POST | `/api/conn` | 读 / 写服务连接地址 |
| POST | `/api/conn/test` | 测试音乐/影视服务连通 |
| GET / POST | `/api/targets` | 下载器列表的增删改、设为默认 |
| GET | `/api/search?q=&type=music\|video` | 搜索，返回带 `local` / `lmatch` / `done` / `cloud` 标记的条目 |
| GET | `/api/lib/list?q=` | 本地音乐库列表（歌名 / 歌手 / 专辑 / 大小 / 有无歌词），最多 600 条 |
| GET | `/api/lib/lyric?p=` | 读同名 `.lrc`，没有就返回空 |
| GET | `/api/lyric/q?name=&artist=&dur=` | 按歌名 + 歌手 + 时长找同步歌词（带时间轴） |
| GET | `/api/lib/cover?p=` | 读音频内嵌封面，没有返回 404 |
| GET | `/api/cover/find?name=&artist=&key=` | 在线补专辑封面，命中缓存在 `/config/covers` |
| GET | `/api/lib/stream?p=` | 本地文件播放流，支持 Range（206 / 416） |
| GET | `/api/preview?u=` | 在线试听代理（只放行 go-music-dl 的取流地址），透传 Range |
| POST | `/api/lib/del` | 删除单曲，实际是移到 `MUSIC_DIR/.trash` |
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

# 数据文件

| 路径 | 内容 | 说明 |
|---|---|---|
| `/config/config.json` | 全部设置 | 含网盘 Cookie，明文存储，注意宿主目录权限 |
| `/config/downloads.json` | 音乐/影视下载记录 | 各最多 200 条，去重前置 |

两个文件不进仓库。
