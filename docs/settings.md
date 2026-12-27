[← 返回 README](../README.md)

# 设置页怎么填

## 外观

自动 / 浅色 / 深色，存在浏览器 `localStorage`（键名 `mh_theme`），换设备要重选。

## 服务连接

- 音乐服务地址：go-music-dl 的地址，搜歌、下歌都走它。示例 `http://你的主机IP:8088`
- 影视搜索地址：pansou 的地址，搜片、找磁力/网盘链接走它。示例 `http://你的主机IP:7080`
- 两个都填上再点保存。下面的「测试连接」会真的发一次请求，通过才提示成功。

## 下载器

四张卡并列（CloudDrive2 / OpenList / qBittorrent / aria2），每张卡都有完整的保存、测试连接、设为默认、删除四个按钮。默认项全局唯一，删除默认会自动补一个。

- CloudDrive2：地址 + 你登录 CD2 的账号密码 + 目标路径（网盘里的目录，如 `/115/云下载`）。磁力和 115 离线都靠它。
- OpenList：地址 + 管理员账号密码 + 目标路径。
- qBittorrent：WebUI 地址 + 账号密码 + 本地保存路径。
- aria2：RPC 地址 + token。

各家能落到哪些网盘，见 [支持的网盘](netdisk.md)。

## 网盘转存

夸克 / UC / 115 / 百度。

- 夸克、UC、115：粘贴登录后的 Cookie。
- 百度：必须整段 Cookie，里面要有 `BDUSS=`（只填账号密码不行）。取法：浏览器登录 pan.baidu.com → F12 → Network → 任一请求 → 复制整段 Cookie。
- 目标目录：转存进哪个文件夹，如 `/影视分享`。

## Telegram 机器人（可选）

- Bot Token：Telegram 里找 `@BotFather`，发 `/newbot` 按提示创建后拿到。
- Chat ID：给 `@userinfobot` 发任意消息即可看到。

## 影视下载、转存与顺序

三段切换：下载器 / 转存 / 顺序。第三段决定影视搜索结果里各来源分组的显示与先后 —— 勾上的才显示，勾选顺序即排列顺序。
