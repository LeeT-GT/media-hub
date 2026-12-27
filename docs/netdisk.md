[← 返回 README](../README.md)

# 支持的网盘

分两条链路，能力不一样，别混。

## 下载：磁力 / 直链最后落到哪

| 下载器 | 能落地的网盘 | 说明 |
|---|---|---|
| **CloudDrive2** | **只有 115** | 实测 115 的 `canOfflineDownload=True`、`canAddShareLink=False`；百度、天翼、阿里云盘 Open、小雅在当前 CD2 版本都返回 False。所以这条路只做「磁力 → 115 离线」，做不了分享链接转存（那部分归 `app/transfer.py`） |
| **OpenList** | 看你在 OpenList 里挂了哪些驱动 | 代码按 115 / PikPak / 迅雷 / 夸克 / qBittorrent / aria2 / Transmission 探测离线下载能力 |
| **qBittorrent** | 本地磁盘，不是网盘 | BT 种子 / 直链 |
| **aria2** | 本地磁盘，不是网盘 | 直链 / 磁力，取决于 aria2 自己的配置 |

想让下载落到 115 以外的网盘，只有两条路：在 OpenList 里挂对应驱动，或者换 CloudDrive2 的版本看它是否支持（当前版本不支持）。

## 转存：别人的分享能存进哪个网盘

| 网盘 | 状态 | 需要什么 |
|---|---|---|
| **百度网盘** | 已实现，且是唯一在本项目里实测通过的 | 整段 Cookie，里面必须有 `BDUSS=`；支持带提取码的分享，验码后会拿新的 `BDCLND` 密钥继续请求 |
| **夸克网盘** | 已实现，未实测 | 登录后的整段 Cookie；支持提取码 |
| **UC 网盘** | 已实现，未实测 | 与夸克同一套接口，整段 Cookie；支持提取码 |
| **115 网盘** | 已实现，未实测 | 登录后的整段 Cookie；支持提取码 |
| 天翼、123、迅雷、阿里云盘、PikPak、移动云盘 | **未实现** | pansou 能搜到、结果里也会展示，但点「转存」会提示暂不支持 |

要新增一家，就在 `app/transfer.py` 里照着 `baidu_save` 写一个 save 函数，再注册进文件末尾的 `PROVIDERS`。

---

## CloudDrive2 与 115 离线下载

`app/app.py` 通过 gRPC 调用 CloudDrive2（默认端口 19798）来列目录和提交离线任务。做了降级处理：`grpcio` 导入失败或连不上时，`CD2_READY=False`，相关按钮提示去设置页配下载器，其他功能照常。

几个实测结论：

- 115 的 `canOfflineDownload=True` 且 `canAddShareLink=False`，所以 CD2 这条路只能做「磁力 → 115 离线」，做不了分享链接转存（那部分走内置的 `transfer.py`）。
- 百度、天翼、阿里云盘 Open、小雅在当前 CD2 版本下都返回 False。
- 列目录用的是流式 RPC（`ListSubFileRequest` → `SubFilesReply`），必须在 channel 关闭前把流读完，否则会 `CANCELLED: Channel closed!`。

### 自己重新生成 gRPC 桩

```bash
pip install grpcio-tools==1.86.1 protobuf==7.37.1
python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. clouddrive.proto
```

版本要和 `Dockerfile` 里固定的版本一致，`clouddrive.proto` 从 CloudDrive2 的发布包或源码里取。版本不一致时运行时会出现 protobuf 版本校验报错。

> `app/clouddrive_pb2.py` 和 `app/clouddrive_pb2_grpc.py` 是生成物，仓库里直接附带，省得每个人自己装 `grpcio-tools` 重新生成。
