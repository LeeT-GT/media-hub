#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Media Hub —— 音乐 / 影视 一站式下载中心
单容器、零第三方依赖（仅标准库）：WebUI + Telegram Bot 同进程

环境变量:
  MUSIC_BASE    go-music-dl 地址，默认 http://127.0.0.1:8088
  PANSOU_BASE   pansou 地址，默认 http://127.0.0.1:7080
  MUSIC_DIR     音乐库目录（只用于检测新文件），默认 /music
  CONFIG_PATH   配置文件，默认 /config/config.json
  PORT          监听端口，默认 8080
"""
import json
import os
import re
import threading
import time
import hashlib
import shutil
import urllib.parse
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:  # CD2 走 gRPC，镜像里没装就自动降级
    import grpc as _grpc
    import clouddrive_pb2 as _cdpb
    import clouddrive_pb2_grpc as _cdgrpc
    from google.protobuf import empty_pb2 as _empty
    CD2_READY = True
except Exception as _cd2_e:  # noqa: BLE001
    CD2_READY = False
    CD2_ERR = str(_cd2_e)

try:  # 内置转存引擎
    import transfer as TR
    TR_READY = True
except Exception as _tr_e:  # noqa: BLE001
    TR_READY = False
    TR_ERR = str(_tr_e)

HERE = os.path.dirname(os.path.abspath(__file__))
MUSIC = os.environ.get("MUSIC_BASE", "http://127.0.0.1:8088").rstrip("/")
PANSOU = os.environ.get("PANSOU_BASE", "http://127.0.0.1:7080").rstrip("/")
LIB = os.environ.get("MUSIC_DIR", "/music")
CFG = os.environ.get("CONFIG_PATH", "/config/config.json")
PORT = int(os.environ.get("PORT", "8080"))

LOCK = threading.Lock()
TASKS = []
SEQ = [0]
SETTINGS = {"tg_token": "", "tg_chat": "", "pans": {},
            "music_base": "", "pansou_base": "", "vorder": [], "vhidden": []}
TG = {"offset": 0, "alive": False, "err": ""}

# ------------------------------------------------------- 下载记录 / 本地比对
HIST_PATH = os.path.join(os.path.dirname(CFG), "downloads.json")
HIST = {"music": [], "video": []}
_LIB = {"at": 0.0, "map": {}}


def _hist_load():
    global HIST
    try:
        with open(HIST_PATH, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            HIST = {"music": list(d.get("music") or []),
                    "video": list(d.get("video") or [])}
    except Exception:
        HIST = {"music": [], "video": []}


def _hist_save():
    try:
        with open(HIST_PATH, "w", encoding="utf-8") as f:
            json.dump(HIST, f, ensure_ascii=False)
    except Exception:
        pass


def _hnorm(s):
    """归一化：去扩展名、去括号备注、只留中英文数字"""
    s = (s or "").lower()
    s = re.sub(r"\.(mp3|m4a|flac|wav|aac|ogg|ape|wma|alac|dsf)$", "", s)
    s = re.sub(r"[\(（\[【].*?[\)）\]】]", "", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", s)
    return s


def mkey(artist, name):
    return _hnorm(artist) + "|" + _hnorm(name) + "|" + _ver(name)


VER_WORDS = ("live", "现场", "演唱会", "伴奏", "纯音乐", "instrumental", "remix",
             "dj", "电音", "acoustic", "不插电", "钢琴", "吉他", "男声", "女声",
             "童声", "粤语", "国语", "日语", "韩语", "英语", "烟嗓", "清唱",
             "翻唱", "demo", "重制", "新版", "慢摇", "加速", "降调", "升调",
             "karaoke", "8d", "3d", "抒情", "合唱", "对唱")


def _ver(name):
    """抽版本标记（Live / DJ / 伴奏 / 粤语 / 女声…），用来区分同名不同版本"""
    s = (name or "").lower()
    tags = [w for w in VER_WORDS if w in s]
    return "|".join(sorted(set(tags)))


def vkey(url):
    """磁力取 btih，网盘分享取分享 id，其余用链接摘要"""
    u = (url or "").strip()
    m = re.search(r"btih:([0-9a-zA-Z]{32,40})", u, re.I)
    if m:
        return "magnet:" + m.group(1).lower()
    m = re.search(r"(?:/s/|/share/|surl=|/web/mainv2\?[^#]*fid=)([0-9a-zA-Z_-]{6,})", u)
    if m:
        return "share:" + m.group(1).lower()
    return "url:" + hashlib.md5(u.encode("utf-8")).hexdigest()[:16]


def hist_add(kind, key, title, extra=""):
    rows = HIST.setdefault(kind, [])
    rows[:] = [r for r in rows if r.get("key") != key]
    rows.insert(0, {"key": key, "title": (title or "")[:160],
                    "extra": (extra or "")[:300], "at": int(time.time())})
    del rows[200:]
    _hist_save()


def hist_at(kind, key):
    for r in HIST.get(kind) or []:
        if r.get("key") == key:
            return int(r.get("at") or 0)
    return 0


def lib_index():
    """本地音乐库索引（文件名规则：歌手 - 歌名.ext），30 秒缓存"""
    now = time.time()
    if now - _LIB["at"] < 30 and _LIB["map"]:
        return _LIB["map"]
    idx = {}
    try:
        for fn in os.listdir(LIB):
            if not re.search(r"\.(mp3|m4a|flac|wav|aac|ogg|ape|wma|alac|dsf)$", fn, re.I):
                continue
            stem = re.sub(r"\.[^.]+$", "", fn)
            artist, _, name = stem.partition(" - ")
            ver = _ver(stem)
            for k in (_hnorm(artist + (name or stem)), _hnorm(name or stem), _hnorm(stem)):
                if k:
                    idx.setdefault(k, (fn, ver))
    except Exception:
        pass
    _LIB.update(at=now, map=idx)
    return idx


def lib_hit(item):
    """返回 (文件名, 匹配强度)
    exact   = 歌手、歌名、版本（Live/DJ/粤语…）都对上
    version = 同歌手同歌名，但版本不一样（比如本地是原版，搜到的是 Live 版）
    name    = 只有歌名对上（可能是别人唱的同名歌）
    """
    idx = lib_index()
    nm = _hnorm(item.get("name"))
    ar = _hnorm(item.get("artist"))
    if not nm:
        return "", ""
    ver = _ver(item.get("name"))
    if ar and (ar + nm) in idx:
        fn, v = idx[ar + nm]
        return fn, ("exact" if v == ver else "version")
    if nm in idx:
        fn, v = idx[nm]
        return fn, ("version" if (ar and v != ver) else "name")
    return "", ""


def music_base():
    """音乐服务地址：设置页里填了就用填的，没填用环境变量默认值"""
    return ((SETTINGS.get("music_base") or "").strip() or MUSIC).rstrip("/")


def pansou_base():
    """影视搜索服务地址：设置页里填了就用填的，没填用环境变量默认值"""
    return ((SETTINGS.get("pansou_base") or "").strip() or PANSOU).rstrip("/")

SRC_LABEL = {
    "kugou": "酷狗", "netease": "网易云", "qq": "QQ音乐", "kuwo": "酷我",
    "migu": "咪咕", "qianqian": "千千", "fivesing": "5sing", "joox": "JOOX",
    "youtube": "YouTube", "mitu": "咪兔", "bilibili": "B站", "douyin": "抖音",
}

# 音源可用性权重：酷狗需 cookie、目前取不到地址，压到最低
SRC_BONUS = {"netease": 12, "qq": 10, "kuwo": 8, "migu": 6, "apple": 4, "kugou": 0}

# 下载目标类型：离线下载 / 远程下载器
TARGET_KINDS = {
    "cd2": "CloudDrive2",
    "openlist": "OpenList",
    "qb": "qBittorrent",
    "aria2": "aria2",
}
TARGET_DEFAULT = {"cd2": "/115/云下载", "openlist": "/", "qb": "/downloads",
                  "aria2": "", "cloudsaver": ""}


def targets():
    return SETTINGS.setdefault("targets", [])


def find_target(tid):
    for t in targets():
        if str(t.get("id")) == str(tid):
            return t
    return None


def default_target():
    ts = [t for t in targets() if t.get("enabled", True)]
    for t in ts:
        if t.get("default"):
            return t
    return ts[0] if ts else None


# ---------------- 各类型：提交 + 测试 ----------------
def _ol_token(tg, force=False):
    """OpenList：用用户名密码换 token（缓存 12 小时）"""
    if tg.get("token") and not force:
        return tg["token"]
    if not (tg.get("user") and tg.get("pass")):
        return tg.get("token") or ""
    r = http_post_json(tg["base"].rstrip("/") + "/api/auth/login",
                       {"username": tg["user"], "password": tg["pass"]}, timeout=20)
    tok = ((r.get("data") or {}).get("token") or "")
    if tok:
        tg["token"] = tok
    return tok


def _ol_headers(tg):
    return {"Authorization": _ol_token(tg), "Content-Type": "application/json"}


def _ol_call(tg, path, payload=None, method="POST"):
    url = tg["base"].rstrip("/") + path
    hd = _ol_headers(tg)
    if method == "GET":
        req = urllib.request.Request(url, headers={"Authorization": _ol_token(tg),
                                                  "User-Agent": "MediaHub/1.0"})
    else:
        req = urllib.request.Request(url, data=json.dumps(payload or {}).encode(),
                                     headers=dict(hd, **{"User-Agent": "MediaHub/1.0"}))
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


# ---- CloudSaver：网盘分享链转存 ----
CS_KIND = {"quark": "quark", "115": "cloud115", "tianyi": "tianyi", "123": "pan123"}


def _cs_kind(url):
    u = (url or "").lower()
    if "quark.cn" in u:
        return "quark"
    if "115.com" in u or "115cdn" in u or "anxia.com" in u:
        return "cloud115"
    if "cloud.189.cn" in u or "h5.cloud.189" in u:
        return "tianyi"
    if "123pan.com" in u or "123684.com" in u or "123865.com" in u:
        return "pan123"
    return ""


def _cs_login(tg, force=False):
    if tg.get("token") and not force:
        return tg["token"]
    if not (tg.get("user") and tg.get("pass")):
        return ""
    try:
        r = http_post_json(tg["base"].rstrip("/") + "/api/auth/login",
                           {"username": tg["user"], "password": tg["pass"]}, timeout=20)
    except Exception:
        return ""
    d = r.get("data") if isinstance(r.get("data"), dict) else r
    tok = (d or {}).get("token") or (d or {}).get("accessToken") or ""
    if tok:
        tg["token"] = tok
        try:
            save_cfg()
        except Exception:
            pass
    return tok


def cs_save(tg, url, code, title):
    kind = _cs_kind(url)
    if not kind:
        raise RuntimeError("这个链接的网盘 CloudSaver 不支持（支持 夸克/UC、115、天翼、123）")
    tok = _cs_login(tg)
    if not tok:
        raise RuntimeError("CloudSaver 登录失败：请在设置里填对账号和密码")
    ep = tg["base"].rstrip("/") + "/api/%s/save" % kind
    sp = (tg.get("path") or "").strip()
    variants = [
        {"shareUrl": url, "shareCode": code, "savePath": sp},
        {"shareUrl": url, "code": code, "path": sp},
        {"url": url, "code": code, "savePath": sp},
        {"shareUrl": url, "password": code, "savePath": sp},
    ]
    errs = []
    for i, v in enumerate(variants):
        payload = dict(v)
        if i == 0:
            payload["token"] = tok
        hd = {"Content-Type": "application/json", "User-Agent": "MediaHub/1.0",
              "Authorization": "Bearer " + tok, "token": tok}
        try:
            req = urllib.request.Request(ep, data=json.dumps(payload).encode(), headers=hd)
            with urllib.request.urlopen(req, timeout=90) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            if d.get("success") or d.get("code") in (200, 0):
                return "已转存（%s → %s）" % (kind, sp or "默认目录")
            errs.append(str(d.get("message") or d.get("msg") or d.get("error") or d)[:80])
        except Exception as e:
            errs.append(str(e)[:80])
    raise RuntimeError("转存失败：%s" % " / ".join(errs[:2]))


def target_test(tg):
    kind = tg.get("kind")
    if kind == "cloudsaver":
        tok = _cs_login(tg)
        if not tok:
            return False, "登录失败：请检查 CloudSaver 账号密码（admin 账号）"
        return True, "已登录 CloudSaver，可转存 夸克/UC、115、天翼、123 的分享链接"
    if kind == "cd2":
        a = _cd2_115(tg)
        if a is None:
            return False, "已登录 CloudDrive2，但里面没有挂 115 网盘（离线只支持 115）"
        q = _cd2_call(tg, lambda st, md: st.GetOfflineQuotaInfo(
            _cdpb.OfflineQuotaRequest(cloudName=a.name, cloudAccountId=a.userName,
                                      path=a.path), metadata=md, timeout=25))
        return True, "已连接 CloudDrive2，115 离线剩余 %d 次（已用 %d / 总 %d）" % (q.left, q.used, q.total)
    if kind == "openlist":
        r = _ol_call(tg, "/api/me", method="GET")
        if r.get("code") != 200:
            return False, "登录失败：%s" % r.get("message")
        st = _ol_call(tg, "/api/admin/storage/list", method="GET")
        stores = (st.get("data") or {}).get("content") or []
        keys = ("115", "pikpak", "thunder", "quark", "qbittorrent", "aria2", "transmission")
        off = [s for s in stores
               if any(k in str(s.get("driver") or "").lower() for k in keys)]
        names = "、".join("%s(%s)" % (s.get("mount_path"), s.get("driver")) for s in off) or "无"
        ok = bool(off)
        return ok, ("已登录，可离线的网盘：%s" % names) if ok else \
            "已登录，但没有任何支持离线的网盘（现有：%s）" % (
                "、".join("%s(%s)" % (s.get("mount_path"), s.get("driver")) for s in stores) or "空")
    if kind == "qb":
        base = tg["base"].rstrip("/")
        body = urllib.parse.urlencode({"username": tg.get("user", ""),
                                       "password": tg.get("pass", "")}).encode()
        req = urllib.request.Request(base + "/api/v2/auth/login", data=body,
                                     headers={"User-Agent": "MediaHub/1.0",
                                              "Referer": base})
        with urllib.request.urlopen(req, timeout=20) as r:
            txt = r.read().decode("utf-8", "replace")
        if "Ok" not in txt:
            return False, "登录失败（检查账号密码）"
        v = json.loads(http_get(base + "/api/v2/app/version"))
        return True, "已连接 qBittorrent %s" % v
    if kind == "aria2":
        r = _aria2(tg, "aria2.getVersion")
        return True, "已连接 aria2 %s" % ((r.get("result") or {}).get("version") or "")
    return False, "未知类型"


# ---------------- CD2（CloudDrive2）gRPC：115 离线下载 ----------------
def _cd2_addr(tg):
    b = (tg.get("base") or "127.0.0.1:19798").strip()
    return b.replace("http://", "").replace("https://", "").rstrip("/")


def _cd2_channel(tg):
    return _grpc.insecure_channel(_cd2_addr(tg),
                                  options=[("grpc.max_receive_message_length", 64 << 20)])


def _cd2_token(tg, force=False):
    if tg.get("token") and not force:
        return tg["token"]
    if not CD2_READY:
        raise RuntimeError("镜像缺 grpcio/protobuf，CloudDrive2 不可用")
    ch = _cd2_channel(tg)
    try:
        st = _cdgrpc.CloudDriveFileSrvStub(ch)
        r = st.GetToken(_cdpb.GetTokenRequest(userName=tg.get("user") or "",
                                             password=tg.get("pass") or ""), timeout=25)
    finally:
        ch.close()
    if not getattr(r, "success", True) or not r.token:
        raise RuntimeError("CloudDrive2 登录失败：%s" % (r.errorMessage or "账号或密码不对"))
    tg["token"] = r.token
    return r.token


def _cd2_call(tg, fn, force=False):
    """跑一次 CD2 RPC；token 失效时自动重登一次"""
    last = None
    for attempt in (0, 1):
        tok = _cd2_token(tg, force=(force or attempt == 1))
        ch = _cd2_channel(tg)
        try:
            return fn(_cdgrpc.CloudDriveFileSrvStub(ch), (("authorization", "Bearer " + tok),))
        except _grpc.RpcError as e:
            last = e
            if e.code() == _grpc.StatusCode.UNAUTHENTICATED and attempt == 0:
                tg.pop("token", None)
                continue
            raise RuntimeError("CloudDrive2：%s" % (e.details() or e.code()))
        finally:
            ch.close()
    raise RuntimeError("CloudDrive2：%s" % (getattr(last, "details", lambda: "认证失败")()))


def _cd2_stream(tg, fn, force=False):
    """流式 RPC（如 GetSubFiles）：在 channel 关闭前把流读完，避免 CANCELLED"""
    tok = _cd2_token(tg, force=force)
    ch = _cd2_channel(tg)
    try:
        stub = _cdgrpc.CloudDriveFileSrvStub(ch)
        return list(fn(stub, (("authorization", "Bearer " + tok),)))
    except _grpc.RpcError as e:
        raise RuntimeError("CloudDrive2：%s" % (e.details() or e.code()))
    finally:
        ch.close()


def _cd2_115(tg):
    """找出 CD2 里挂的 115 账户（离线只支持它）"""
    apis = _cd2_call(tg, lambda st, md: st.GetAllCloudApis(_empty.Empty(), metadata=md,
                                                           timeout=25))
    for a in apis.apis:
        if "115" in (a.name + a.path):
            return a
    return None


CD2_DIR = {"at": 0.0, "names": [], "path": ""}


def _cd2_folder(tg):
    return (tg.get("path") or "").strip() or "/115/云下载"


def cd2_dir_names(ttl=180):
    """列 CD2 里「下载落点 + 云下载」两处的条目名，3 分钟缓存"""
    tg = None
    for t in targets():
        if t.get("kind") == "cd2" and t.get("enabled", True):
            tg = t
            break
    if not tg:
        return []
    paths = []
    for p in (_cd2_folder(tg), "/115/云下载"):
        if p and p not in paths:
            paths.append(p)
    key = "|".join(paths)
    now = time.time()
    if CD2_DIR["names"] and now - CD2_DIR["at"] < ttl and CD2_DIR.get("path") == key:
        return CD2_DIR["names"]
    names = []
    for path in paths:
        try:
            replies = _cd2_stream(tg, lambda st, md, p=path: st.GetSubFiles(
                _cdpb.ListSubFileRequest(path=p, forceRefresh=False, checkExpires=False),
                metadata=md, timeout=40))
            for rep in replies:
                for f in list(getattr(rep, "subFiles", []) or []):
                    n = (getattr(f, "name", "") or "").strip()
                    if n:
                        names.append(n)
        except Exception:
            pass
    CD2_DIR.update(at=now, names=names, path=key)
    return names


def cd2_has(title):
    """标题是否已经出现在 CD2 下载目录里（粗匹配：包含关系）"""
    t = _hnorm(title)
    if len(t) < 4:
        return False
    for n in cd2_dir_names():
        k = _hnorm(n)
        if len(k) >= 4 and (t in k or k in t):
            return True
    return False


def _aria2(tg, method, params=None):
    payload = {"jsonrpc": "2.0", "id": "mh", "method": method, "params": []}
    if tg.get("token"):
        payload["params"].append("token:%s" % tg["token"])
    payload["params"] += (params or [])
    r = http_post_json(tg["base"].rstrip("/") + "/jsonrpc", payload, timeout=25)
    if r.get("error"):
        raise RuntimeError(r["error"].get("message") or "aria2 报错")
    return r


def target_submit(tg, url, title=""):
    kind = tg.get("kind")
    if kind == "cd2":
        low = url.lower()
        if not (low.startswith("magnet:") or low.startswith("ed2k:")
                or low.startswith("http://") or low.startswith("https://")):
            raise RuntimeError("CloudDrive2 离线只吃磁力 / ed2k / 直链，网盘分享页请用「打开」手动转存")
        folder = tg.get("path") or "/115/云下载"
        r = _cd2_call(tg, lambda st, md: st.AddOfflineFiles(
            _cdpb.AddOfflineFileRequest(urls=url, toFolder=folder), metadata=md, timeout=45))
        if not getattr(r, "success", False):
            raise RuntimeError(r.errorMessage or "CloudDrive2 拒绝了这个链接")
        return "已提交 CloudDrive2 → 115 离线：%s" % folder
    if kind == "openlist":
        path = tg.get("path") or "/"
        r = _ol_call(tg, "/api/fs/add_offline_download",
                     {"path": path, "urls": [url],
                      "delete_policy": "delete_on_upload_succeed"})
        if r.get("code") != 200:
            raise RuntimeError(r.get("message") or "OpenList 拒绝")
        return "已提交到 OpenList 离线：%s" % path
    if kind == "qb":
        base = tg["base"].rstrip("/")
        body = urllib.parse.urlencode({"username": tg.get("user", ""),
                                       "password": tg.get("pass", "")}).encode()
        req = urllib.request.Request(base + "/api/v2/auth/login", data=body,
                                     headers={"User-Agent": "MediaHub/1.0", "Referer": base})
        with urllib.request.urlopen(req, timeout=20):
            pass
        bnd = "----mh%s" % int(time.time() * 1000)
        parts = []
        for k, v in (("urls", url), ("savepath", tg.get("path") or "")):
            parts.append("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                         % (bnd, k, v))
        data = ("".join(parts) + "--%s--\r\n" % bnd).encode()
        req = urllib.request.Request(base + "/api/v2/torrents/add", data=data,
                                     headers={"Content-Type":
                                              "multipart/form-data; boundary=%s" % bnd,
                                              "User-Agent": "MediaHub/1.0", "Referer": base})
        with urllib.request.urlopen(req, timeout=40) as r:
            txt = r.read().decode("utf-8", "replace").strip()
        if txt not in ("Ok.", "Ok"):
            raise RuntimeError("qB 返回：%s" % txt[:80])
        return "已提交到 qBittorrent%s" % (("：" + tg["path"]) if tg.get("path") else "")
    if kind == "aria2":
        _aria2(tg, "aria2.addUri", [[url], {"dir": tg.get("path") or "/downloads"}])
        return "已提交到 aria2"
    raise RuntimeError("未知类型")


def page_html():
    # 前端独立放在 web/ 目录；同目录、../web、PAGE_PATH、容器内 /web 都认
    for p in (os.path.join(HERE, "page.html"),
              os.path.join(HERE, "..", "web", "page.html"),
              os.environ.get("PAGE_PATH") or "",
              "/web/page.html",
              "/app/page.html"):
        try:
            with open(p, encoding="utf-8") as f:
                return f.read()
        except Exception:
            continue
    return "<h1>Media Hub</h1><p>page.html 缺失</p>"


PAGE = page_html()

# ------------------------------------------------------------------ 基础
def load_cfg():
    try:
        with open(CFG, encoding="utf-8") as f:
            SETTINGS.update(json.load(f))
    except Exception:
        pass


def save_cfg():
    os.makedirs(os.path.dirname(CFG) or ".", exist_ok=True)
    tmp = CFG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(SETTINGS, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CFG)


def ensure_default():
    """默认下载器有且只有一个：一个都没有就把第一个设上，多了只留第一个。"""
    ts = targets()
    if not ts:
        return
    ds = [t for t in ts if t.get("default")]
    keep = ds[0] if ds else ts[0]
    changed = False
    for t in ts:
        want = (t is keep)
        if bool(t.get("default")) != want:
            t["default"] = want
            changed = True
    if changed:
        save_cfg()


def http_get(url, timeout=25, raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": "MediaHub/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    return data if raw else data.decode("utf-8", "replace")


def http_post_json(url, payload, timeout=40):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json", "User-Agent": "MediaHub/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def human(n):
    n = float(n or 0)
    if n < 1024:
        return "%d B" % n
    for u in ("KB", "MB", "GB", "TB"):
        n /= 1024.0
        if n < 1024:
            return "%.1f %s" % (n, u)
    return "%.1f PB" % n


def new_task(kind, title):
    with LOCK:
        SEQ[0] += 1
        t = {"id": SEQ[0], "kind": kind, "title": title, "status": "queued",
             "msg": "", "size": 0, "path": "", "ts": time.time()}
        TASKS.insert(0, t)
        del TASKS[150:]
    return t


def upd(t, **kw):
    with LOCK:
        t.update(kw)


# ------------------------------------------------------------------ 音乐
def _score(it, tokens):
    """给结果打分：歌名命中 > 歌手命中 > 专辑命中，全不沾边记 0"""
    s = 0
    name = (it.get("name") or "").lower()
    artist = (it.get("artist") or "").lower()
    album = (it.get("album") or "").lower()
    for t in tokens:
        if not t:
            continue
        if t in name:
            s += 60
        if t in artist:
            s += 50
        if t in album:
            s += 15
    low = name.lower()
    if any(k in low for k in ("live", "伴奏", "cover", "翻唱", "remix", "dj版")):
        s -= 10  # 同名优先录音室版
    return s


def music_search(kw, limit=12):
    page = http_get("%s/music/search?q=%s" % (music_base(), urllib.parse.quote(kw)))
    tokens = [t.lower() for t in re.split(r"[\s|、,，/]+", kw.strip()) if t]
    out = []
    seen = set()

    def take(block):
        m = re.search(r'href=["\'](/music/download\?[^"\']+)["\']', block)
        if not m:
            return False
        href = m.group(1).replace("&amp;", "&")
        q = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        g = lambda k: (q.get(k) or [""])[0]
        if not g("id") or g("id") in seen:
            return False
        seen.add(g("id"))
        d = re.search(r'tag-duration["\'][^>]*>([^<]+)<', block)
        item = {
            "id": g("id"), "source": g("source"),
            "source_label": SRC_LABEL.get(g("source"), g("source") or "未知"),
            "name": g("name"), "artist": g("artist"), "album": g("album"),
            "cover": g("cover"), "extra": g("extra"),
            "href": href,
            "duration": d.group(1).strip() if d else "",
        }
        item["score"] = _score(item, tokens) + SRC_BONUS.get(item["source"], 0)
        item["match"] = _score(item, tokens) > 0
        item["local"], item["lmatch"] = lib_hit(item)
        item["done"] = hist_at("music", mkey(item.get("artist"), item.get("name")))
        out.append(item)
        return True

    for block in re.split(r'class=["\']song-card[^"\']*["\']', page)[1:]:
        take(block[:12000])
        if len(out) >= limit * 2:
            break

    if not out:  # 兜底：直接扫所有下载链接
        for m in re.finditer(r'href=["\'](/music/download\?[^"\']+)["\']', page):
            take(m.group(1))
            if len(out) >= limit * 2:
                break

    out.sort(key=lambda x: -x["score"])
    return out[:limit]


def _snapshot():
    s = set()
    for root, _, files in os.walk(LIB):
        for f in files:
            s.add(os.path.join(root, f))
    return s


def _secs(txt):
    try:
        parts = [int(x) for x in txt.split(":")]
    except Exception:
        return 0
    t = 0
    for p in parts:
        t = t * 60 + p
    return t


def _sniff_ext(data, ctype):
    head = data[:4]
    if head[:3] == b"ID3":
        return "mp3"
    if head == b"fLaC":
        return "flac"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"RIFF":
        return "wav"
    if head[4:8] == b"ftyp":
        return "m4a"
    ct = (ctype or "").lower()
    for k, v in (("mpeg", "mp3"), ("mp3", "mp3"), ("flac", "flac"),
                 ("mp4", "m4a"), ("m4a", "m4a"), ("aac", "aac"),
                 ("ogg", "ogg"), ("wav", "wav")):
        if k in ct:
            return v
    return "mp3"


def _safe(name):
    return re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name).strip() or "未命名"


def _fetch(item):
    """向 music-dl 要音频流并自己落盘（它只回数据、不存盘）"""
    qs = urllib.parse.urlencode({
        "id": item.get("id", ""), "source": item.get("source", ""),
        "name": item.get("name", ""), "artist": item.get("artist", ""),
        "album": item.get("album", ""), "cover": item.get("cover", ""),
        "extra": item.get("extra", ""),
    })
    url = "%s/music/download?%s" % (music_base(), qs)
    req = urllib.request.Request(url, headers={"User-Agent": "MediaHub/1.0"})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
        ctype = r.headers.get("Content-Type", "")
    if len(data) < 60 * 1024:  # 明显不是音频
        raise RuntimeError("返回内容过小（%d B）" % len(data))
    ext = _sniff_ext(data, ctype)
    base = _safe("%s - %s" % (item.get("artist") or "未知歌手",
                             re.sub(r"[\s]*[\(（\[【].*$", "", item.get("name") or "")))
    dest = os.path.join(LIB, base + "." + ext)
    n = 2
    while os.path.exists(dest):
        dest = os.path.join(LIB, "%s (%d).%s" % (base, n, ext))
        n += 1
    tmp = dest + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, dest)
    try:  # 让宿主侧飞牛/Emby 能正常读写
        os.chown(dest, 1000, 1000)
        os.chmod(dest, 0o644)
    except Exception:
        pass
    return dest


def _candidates(item):
    """主选 + 同名不同音源的备选（酷狗常取不到地址，自动换源）"""
    cands = [item]
    base = re.sub(r"[\s(\[（【].*$", "", item.get("name") or "").strip()
    if not base:
        return cands
    try:
        kw = ("%s %s" % (item.get("artist", ""), base)).strip()
        for a in music_search(kw, 16):
            if len(cands) >= 5:
                break
            if a["id"] == item["id"] or a["source"] == item.get("source"):
                continue
            if a["name"].startswith(base) and (a.get("artist") or "") == (item.get("artist") or ""):
                cands.append(a)
    except Exception:
        pass
    return cands


def music_download(task, item):
    upd(task, status="downloading", msg="正在下载…")
    found, why, used = None, "", item
    for i, cand in enumerate(_candidates(item)):
        if i:
            upd(task, msg="%s 没下成，换 %s 重试…" % (
                used.get("source_label"), cand.get("source_label")))
        used = cand
        try:
            found = _fetch(cand)
            break
        except Exception as e:
            why = str(e)[:80]

    if not found:
        upd(task, status="failed", msg="各音源都没下成（%s）" % (why or "未知原因"))
        return None

    sz = os.path.getsize(found)
    ext = os.path.splitext(found)[1].lstrip(".").upper() or "?"
    sec = _secs(item.get("duration", ""))
    if ext in ("FLAC", "WAV", "APE", "ALAC", "DSF", "AIFF"):
        quality = "无损"
    elif sec:
        quality = "%d kbps" % round(sz * 8 / sec / 1000)
    else:
        quality = "未知码率"
    upd(task, status="done", size=sz, path=found, msg="%s · %s" % (ext, quality))
    try:
        hist_add("music", mkey(item.get("artist"), item.get("name")),
                 "%s - %s" % (item.get("artist") or "?", item.get("name") or "?"),
                 os.path.basename(found))
    except Exception:
        pass
    return {"path": found, "size": sz, "ext": ext, "quality": quality}


# ------------------------------------------------------------------ 影视
# 影片链接类型：中文名 + 使用方式（磁力 vs 网盘）
VTYPE = {
    "magnet": ("磁力链接", "magnet",
               "点 ↓ 下载 交给已配好的下载器（CloudDrive2 / OpenList / qB / aria2）"),
    "115": ("115 网盘", "netdisk", "点 ⤒ 转存 直接进你的 115（需先在设置填 cookie）；没填就点「打开」手动存"),
    "quark": ("夸克网盘", "netdisk", "点 ⤒ 转存 直接进你的夸克（需先在设置填 cookie）；没填就点「打开」手动存"),
    "aliyun": ("阿里云盘", "netdisk", "阿里云盘暂未内置，点「打开」转存到自己云盘"),
    "baidu": ("百度网盘", "netdisk", "点 ⤒ 转存 直接进你的百度网盘（需先在设置填 Cookie，含 BDUSS）；没填就点「打开」输提取码手动存"),
    "uc": ("UC 网盘", "netdisk", "点 ⤒ 转存 直接进你的 UC（需先在设置填 cookie）；没填就点「打开」手动存"),
    "xunlei": ("迅雷云盘", "netdisk", "点「打开」转存，或用迅雷客户端直接离线下载"),
    "tianyi": ("天翼云盘", "netdisk", "天翼暂未内置，点「打开」转存 → 用天翼云盘客户端下载"),
    "123": ("123 网盘", "netdisk", "点「打开」转存到自己网盘"),
    "pikpak": ("PikPak", "netdisk", "点「打开」存到 PikPak"),
    "guangya": ("光鸭云盘", "netdisk", "点「打开」转存到自己网盘"),
    "others": ("其他来源", "netdisk", "复制链接到对应 App 打开"),
}

# 影视结果分组默认顺序（设置页可调）
VORDER_DEF = ["magnet", "quark", "baidu", "115", "uc", "aliyun",
              "xunlei", "tianyi", "123", "pikpak", "guangya", "others"]


def vorder():
    """当前生效的分组顺序：设置里存的优先，未知 key 丢掉，缺的补在末尾"""
    saved = [k for k in (SETTINGS.get("vorder") or []) if k in VORDER_DEF]
    return saved + [k for k in VORDER_DEF if k not in saved]


def video_search(kw, per=6):
    raw = http_get("%s/api/search?kw=%s" % (pansou_base(), urllib.parse.quote(kw)), timeout=45)
    data = json.loads(raw)
    merged = ((data.get("data") or {}).get("merged_by_type")) or {}
    order = vorder()
    hidden = set(SETTINGS.get("vhidden") or [])
    groups = []
    for t in order + [k for k in merged if k not in order]:
        if t in hidden:
            continue
        blob = merged.get(t)
        if not blob:
            continue
        items = blob.get("items") if isinstance(blob, dict) else blob
        if not items:
            continue
        rows = [{
            "title": it.get("note") or it.get("title") or it.get("name") or "未命名",
            "url": it.get("url") or "",
            "password": it.get("password") or "",
            "size": it.get("size") or it.get("file_size") or "",
            "time": (it.get("datetime") or it.get("time") or "")[:10],
            "done": hist_at("video", vkey(it.get("url") or "")),
            "cloud": cd2_has(it.get("note") or it.get("title") or it.get("name") or ""),
        } for it in items[:per]]
        total = (blob.get("total") if isinstance(blob, dict) else None) or len(items)
        label, kind, how = VTYPE.get(t, (t, "netdisk", "复制链接到对应 App 里打开"))
        groups.append({"type": label, "key": t, "kind": kind, "how": how,
                       "total": total, "items": rows})
    return {"total": (data.get("data") or {}).get("total", 0), "groups": groups}


# ------------------------------------------------------------------ Telegram
def tg_call(method, payload=None, timeout=45):
    tok = (SETTINGS.get("tg_token") or "").strip()
    if not tok:
        raise RuntimeError("未配置 token")
    url = "https://api.telegram.org/bot%s/%s" % (tok, method)
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json", "User-Agent": "MediaHub/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def tg_send(text, chat=None):
    chat = str(chat or SETTINGS.get("tg_chat") or "").strip()
    if not chat:
        return
    try:
        tg_call("sendMessage", {"chat_id": chat, "text": text[:3900],
                                "disable_web_page_preview": True})
    except Exception:
        pass


def fmt_music(items):
    hit = sum(1 for x in items if x.get("match"))
    lines = ["🎵 找到 %d 条（精确 %d 条）：" % (len(items), hit)]
    for i, it in enumerate(items[:6], 1):
        mark = "" if it.get("match") else "~ "
        lines.append("%d. %s%s - %s ｜ %s ｜ %s" % (
            i, mark, it["artist"] or "?", it["name"], it["source_label"],
            it["duration"] or "-"))
    lines.append("\n~ 表示模糊结果，可能不是你要的。")
    lines.append("默认下第 1 条；/m2 <关键词> 可换版本。")
    return "\n".join(lines)


def fmt_video(res):
    if not res["groups"]:
        return "🍿 没搜到资源"
    lines = ["🍿 共 %s 条：" % res["total"]]
    for g in res["groups"][:4]:
        lines.append("\n【%s】%s 条" % (g["type"], g["total"]))
        for it in g["items"][:3]:
            lines.append("· " + it["title"][:64])
    return "\n".join(lines)


def do_music(item, chat):
    t = new_task("music", "%s - %s" % (item.get("artist") or "?", item.get("name")))

    def run():
        r = music_download(t, item)
        if r:
            tg_send("✅ 已保存\n%s\n%s · %s\n%s" % (
                os.path.basename(r["path"]), human(r["size"]), r["quality"], r["path"]), chat)
        else:
            tg_send("❌ 下载失败：%s" % t["msg"], chat)

    threading.Thread(target=run, daemon=True).start()


def tg_handle(msg):
    chat = str((msg.get("chat") or {}).get("id", ""))
    text = (msg.get("text") or "").strip()
    if not text.startswith("/"):
        return
    cmd, _, arg = text.partition(" ")
    cmd = cmd.split("@")[0].lower()
    arg = arg.strip()

    if cmd in ("/start", "/help"):
        tg_send("Media Hub 已就绪\n\n"
                "/m 歌名 [歌手] — 搜歌并自动下载到音乐库\n"
                "/v 片名 — 搜影视资源\n"
                "/s 关键词 — 音乐 + 影视一起搜", chat)
        return

    if cmd == "/m":
        if not arg:
            return tg_send("用法：/m 歌名 歌手", chat)
        tg_send("🔍 %s" % arg, chat)
        items = music_search(arg)
        if not items:
            return tg_send("没搜到，换个关键词", chat)
        tg_send(fmt_music(items), chat)
        best = next((x for x in items if x.get("match")), items[0])
        if not best.get("match"):
            tg_send("⚠️ 没有精确匹配，先下最接近的那条", chat)
        do_music(best, chat)
        return

    if re.fullmatch(r"/m[2-9]", cmd):
        idx = int(cmd[2:]) - 1
        if not arg:
            return tg_send("用法：%s 歌名 歌手" % cmd, chat)
        items = music_search(arg)
        if idx >= len(items):
            return tg_send("只有 %d 条可选" % min(len(items), 6), chat)
        do_music(items[idx], chat)
        return

    if cmd == "/v":
        if not arg:
            return tg_send("用法：/v 片名", chat)
        tg_send("🔍 %s" % arg, chat)
        try:
            tg_send(fmt_video(video_search(arg)), chat)
        except Exception as e:
            tg_send("搜索失败：%s" % e, chat)
        return

    if cmd == "/s":
        if not arg:
            return tg_send("用法：/s 关键词", chat)
        try:
            items = music_search(arg, limit=4)
            tg_send(fmt_music(items) if items else "🎵 音乐无结果", chat)
        except Exception as e:
            tg_send("音乐失败：%s" % e, chat)
        try:
            tg_send(fmt_video(video_search(arg)), chat)
        except Exception as e:
            tg_send("影视失败：%s" % e, chat)


def tg_loop():
    while True:
        if not (SETTINGS.get("tg_token") or "").strip():
            TG["alive"] = False
            TG["err"] = "未配置 token"
            time.sleep(4)
            continue
        try:
            r = tg_call("getUpdates", {"offset": TG["offset"], "timeout": 25}, timeout=45)
            TG["alive"] = True
            TG["err"] = ""
            for u in r.get("result", []):
                TG["offset"] = u["update_id"] + 1
                m = u.get("message")
                if m:
                    try:
                        tg_handle(m)
                    except Exception:
                        pass
        except Exception as e:
            TG["alive"] = False
            TG["err"] = str(e)[:140]
            time.sleep(8)


# ------------------------------------------------------------------ HTTP
# ---------------- 本地音乐库：浏览 / 试听 / 歌词 / 封面 ----------------
AUDIO_EXT = (".mp3", ".m4a", ".flac", ".wav", ".ogg", ".aac")
CTYPE = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".mp4": "audio/mp4",
         ".flac": "audio/flac", ".wav": "audio/wav", ".ogg": "audio/ogg",
         ".aac": "audio/aac"}


def lib_safe(rel):
    """把请求里的文件名安全地落到音乐库目录内，防目录穿越"""
    base = os.path.abspath(LIB)
    p = os.path.abspath(os.path.join(base, rel or ""))
    if p != base and not p.startswith(base + os.sep):
        return None
    return p if os.path.isfile(p) else None


_ID3C = {}


def _id3_text(path, frame="TALB"):
    """纯 Python 读 ID3v2 文本帧（专辑等），带 (路径, mtime) 缓存，避免每次列表都重解析"""
    try:
        st = os.stat(path)
    except Exception:
        return ""
    key = (path, int(st.st_mtime))
    if key in _ID3C:
        return _ID3C[key]
    val = ""
    try:
        with open(path, "rb") as f:
            h = f.read(10)
            if len(h) >= 10 and h[:3] == b"ID3":
                ver = h[3]
                sz = ((h[6] & 0x7F) << 21) | ((h[7] & 0x7F) << 14) | \
                     ((h[8] & 0x7F) << 7) | (h[9] & 0x7F)
                data = f.read(sz)
                i = 0
                while i + 10 <= len(data):
                    fid = data[i:i + 4]
                    if not fid.strip(b"\x00"):
                        break
                    if ver >= 4:
                        fsz = ((data[i + 4] & 0x7F) << 21) | ((data[i + 5] & 0x7F) << 14) | \
                              ((data[i + 6] & 0x7F) << 7) | (data[i + 7] & 0x7F)
                    else:
                        fsz = int.from_bytes(data[i + 4:i + 8], "big")
                    i += 10
                    body = data[i:i + fsz]
                    i += fsz
                    if fid == frame.encode() and body:
                        enc, raw = body[0], body[1:]
                        if enc == 0:
                            val = raw.decode("latin-1", "ignore")
                        elif enc == 1:
                            val = raw.decode("utf-16", "ignore")
                        elif enc == 2:
                            val = raw.decode("utf-16-be", "ignore")
                        else:
                            val = raw.decode("utf-8", "ignore")
                        val = val.replace("\x00", "").strip()
                        break
    except Exception:
        val = ""
    if len(_ID3C) > 2000:
        _ID3C.clear()
    _ID3C[key] = val
    return val


def lib_scan(q=""):
    """扫音乐库，返回曲目清单；文件名按「歌手 - 歌名」拆开"""
    base = os.path.abspath(LIB)
    q = (q or "").strip().lower()
    out = []
    try:
        names = os.listdir(base)
    except Exception:
        return out
    for n in names:
        if not n.lower().endswith(AUDIO_EXT):
            continue
        p = os.path.join(base, n)
        try:
            st = os.stat(p)
        except Exception:
            continue
        stem = os.path.splitext(n)[0]
        artist, title = "", stem
        if " - " in stem:
            a, t = stem.split(" - ", 1)
            artist, title = a.strip(), t.strip()
        if q and q not in n.lower():
            continue
        out.append({"n": n, "artist": artist, "title": title,
                    "album": _id3_text(p),
                    "size": st.st_size, "mtime": int(st.st_mtime),
                    "lrc": os.path.isfile(os.path.splitext(p)[0] + ".lrc")})
    out.sort(key=lambda x: (x["artist"], x["title"]))
    return out


def id3_cover(path):
    """从 mp3 的 ID3v2 里抠 APIC 封面，不依赖第三方库"""
    if not path or not path.lower().endswith(".mp3"):
        return None
    try:
        with open(path, "rb") as f:
            h = f.read(10)
            if len(h) < 10 or h[:3] != b"ID3":
                return None
            ver = h[3]
            sz = ((h[6] & 0x7F) << 21) | ((h[7] & 0x7F) << 14) | \
                 ((h[8] & 0x7F) << 7) | (h[9] & 0x7F)
            data = f.read(min(sz, 6 * 1024 * 1024))
        i = 0
        while i + 10 <= len(data):
            fid = data[i:i + 4]
            if ver == 2:
                hdr, fsz = 6, int.from_bytes(data[i + 3:i + 6], "big")
            elif ver == 4:
                b = data[i + 4:i + 8]
                hdr = 10
                fsz = ((b[0] & 0x7F) << 21) | ((b[1] & 0x7F) << 14) | \
                      ((b[2] & 0x7F) << 7) | (b[3] & 0x7F)
            else:
                hdr, fsz = 10, int.from_bytes(data[i + 4:i + 8], "big")
            if fsz <= 0 or i + hdr + fsz > len(data):
                break
            if fid == b"APIC":
                body = data[i + hdr:i + hdr + fsz]
                enc, rest = body[:1], body[1:]
                z = rest.find(b"\x00")
                mime = rest[:z].decode("latin-1", "ignore") if z >= 0 else ""
                after = rest[z + 1:] if z >= 0 else rest
                if enc == b"\x01":          # UTF-16 描述，双字节对齐找结尾
                    j = 0
                    while j + 1 < len(after):
                        if after[j] == 0 and after[j + 1] == 0:
                            j += 2
                            break
                        j += 2
                    img = after[j:]
                else:
                    j = after.find(b"\x00")
                    img = after[j + 1:] if j >= 0 else after
                if img and mime.startswith("image/"):
                    return mime, img
            i += hdr + fsz
    except Exception:
        return None
    return None


def lib_lyric(path):
    """优先读同名 .lrc；没有就退回内嵌 USLT 纯文本"""
    lrc = os.path.splitext(path)[0] + ".lrc"
    if os.path.isfile(lrc):
        try:
            t = open(lrc, encoding="utf-8", errors="ignore").read()
            if t.strip():
                return t
        except Exception:
            pass
    return ""


def qq_get(url, timeout=12):
    req = urllib.request.Request(url, headers={
        "Referer": "https://y.qq.com/", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def qq_lyric(name, artist="", dur=0):
    """在线试听没有本地音频：按歌名+歌手搜 QQ 音乐，挑时长最接近的那版取同步歌词"""
    name = (name or "").strip()
    if not name:
        return ""
    kw = (name + " " + (artist or "")).strip()
    try:
        d = json.loads(qq_get("https://c.y.qq.com/soso/fcgi-bin/client_search_cp"
                              "?w=%s&format=json&n=10&p=1&cr=1&new_json=1"
                              % urllib.parse.quote(kw)))
        songs = ((d.get("data") or {}).get("song") or {}).get("list") or []
    except Exception:
        return ""
    best, bestdiff = None, None
    for s in songs:
        mid = s.get("mid") or s.get("songmid")
        if not mid:
            continue
        diff = abs((s.get("interval") or 0) - (dur or 0)) if dur else 0
        if name not in (s.get("title") or ""):
            diff += 60          # 标题不完全对上的往后排
        if bestdiff is None or diff < bestdiff:
            best, bestdiff = mid, diff
    if not best or (bestdiff is not None and bestdiff > 90 and dur):
        return ""
    try:
        d = json.loads(qq_get("https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg"
                              "?songmid=%s&format=json&nobase64=1&g_tk=5381" % best))
        return d.get("lyric") or ""
    except Exception:
        return ""


def qq_cover(name, artist="", ident=""):
    """本地/在线没封面时，去 QQ 音乐按歌名+歌手找专辑封面，下载后缓存在 /config/covers"""
    name = (name or "").strip()
    if not name:
        return None
    cdir = os.path.join(os.path.dirname(CFG) or "/config", "covers")
    try:
        os.makedirs(cdir, exist_ok=True)
    except Exception:
        return None
    key = hashlib.md5((ident or (name + "|" + (artist or ""))).encode("utf-8")).hexdigest()
    cache = os.path.join(cdir, key + ".jpg")
    if os.path.isfile(cache) and os.path.getsize(cache) > 2000:
        return cache
    # 歌名常带「(电影《…》主题曲)」这类副标题，搜索与匹配都先用去掉括号的干净名，
    # 否则 QQ 返回的正标题就对不上，白白 miss
    clean = re.sub(r"\s*[\(（\[【].*?[\)）\]】]", "", name).strip() or name
    # 再去掉「- Live」「(现场版)」这类后缀，用录音室版本也能代表这首歌
    clean = re.sub(r"\s*[-－—]\s*(live|现场版|演唱会版|remix|dj版).*$", "", clean, flags=re.I).strip() or clean
    kw = (clean + " " + (artist or "")).strip()
    try:
        d = json.loads(qq_get("https://c.y.qq.com/soso/fcgi-bin/client_search_cp"
                              "?w=%s&format=json&n=10&p=1&cr=1&new_json=1"
                              % urllib.parse.quote(kw)))
        songs = ((d.get("data") or {}).get("song") or {}).get("list") or []
    except Exception:
        return None
    album_mid = ""
    for s in songs:
        tt = (s.get("title") or "")
        if clean not in tt and tt not in clean:
            continue
        alb = s.get("album") or {}
        if isinstance(alb, dict) and alb.get("mid"):
            album_mid = alb["mid"]
            break
    if not album_mid:
        return None
    url = ("https://y.qq.com/music/photo_new/T002R300x300M000%s.jpg" % album_mid)
    try:
        req = urllib.request.Request(url, headers={
            "Referer": "https://y.qq.com/", "User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=12) as r:
            data = r.read()
        if len(data) < 2000:
            return None
        with open(cache, "wb") as f:
            f.write(data)
        return cache
    except Exception:
        return None


class H(BaseHTTPRequestHandler):
    server_version = "MediaHub/1.0"

    def log_message(self, *a):
        pass

    def _out(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _stream(self, path):
        """音频流，支持 Range，拖动进度条不用重下整首"""
        size = os.path.getsize(path)
        ctype = CTYPE.get(os.path.splitext(path)[1].lower(), "application/octet-stream")
        start, end, code = 0, size - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and size:
            if m.group(1):
                start = int(m.group(1))
            if m.group(2):
                end = min(int(m.group(2)), size - 1)
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self.end_headers()
                return
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(64 * 1024, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except Exception:
            pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        p = u.path

        if p in ("/", "/index.html"):
            return self._out(200, PAGE, "text/html; charset=utf-8")

        if p == "/img":
            src = (q.get("u") or [""])[0]
            if not src.startswith("http"):
                return self._out(404, b"", "image/png")
            try:
                return self._out(200, http_get(src, timeout=12, raw=True), "image/jpeg")
            except Exception:
                return self._out(404, b"", "image/png")

        if p.startswith("/static/"):
            nm = p.split("/static/", 1)[1]
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}\.(png|svg|ico|json|webmanifest)", nm):
                return self._out(404, b"", "image/png")
            ctype = {"png": "image/png", "svg": "image/svg+xml", "ico": "image/x-icon",
                     "json": "application/json", "webmanifest": "application/manifest+json"}[
                         nm.rsplit(".", 1)[1]]
            bases = [os.path.dirname(os.environ.get("PAGE_PATH") or ""),
                     os.path.join(HERE, "..", "web"), os.path.join(HERE, "web"), "/web"]
            for base in bases:
                fp = os.path.join(base, nm) if base else ""
                if fp and os.path.isfile(fp):
                    try:
                        with open(fp, "rb") as f:
                            blob = f.read()
                    except Exception:
                        break
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Cache-Control", "public, max-age=604800")
                    self.send_header("Content-Length", str(len(blob)))
                    self.end_headers()
                    try:
                        self.wfile.write(blob)
                    except Exception:
                        pass
                    return
            return self._out(404, b"", "image/png")

        if p == "/api/status":
            music_ok = pansou_ok = False
            try:
                http_get(music_base() + "/music/style.css", timeout=4, raw=True)
                music_ok = True
            except Exception:
                pass
            try:
                http_get(pansou_base() + "/api/health", timeout=4)
                pansou_ok = True
            except Exception:
                pass
            return self._out(200, {"music": music_ok, "pansou": pansou_ok,
                                   "tg": TG["alive"], "tg_err": TG["err"]})

        if p == "/api/search":
            kw = (q.get("q") or [""])[0].strip()
            typ = (q.get("type") or ["all"])[0]
            res = {}
            if kw:
                if typ in ("all", "music"):
                    try:
                        res["music"] = music_search(kw, 10 if typ == "all" else 40)
                    except Exception as e:
                        res["music_error"] = str(e)
                if typ in ("all", "video"):
                    try:
                        res["video"] = video_search(kw, 4 if typ == "all" else 12)
                    except Exception as e:
                        res["video_error"] = str(e)
            return self._out(200, res)

        if p == "/api/tasks":
            with LOCK:
                snap = [dict(t) for t in TASKS[:30]]
            for t in snap:
                t["hsize"] = human(t["size"])
            return self._out(200, snap)

        if p == "/api/settings":
            return self._out(200, {"tg_token": SETTINGS.get("tg_token", ""),
                                   "tg_chat": SETTINGS.get("tg_chat", "")})

        if p == "/api/targets":
            ts = [dict(t) for t in targets()]
            for t in ts:  # 不回显密码/token 明文之外的东西，只给长度标记
                t.pop("token", None)
                if t.get("pass"):
                    t["pass"] = "********"
            return self._out(200, {"kinds": TARGET_KINDS, "targets": ts,
                                   "default": (default_target() or {}).get("id")})

        if p == "/api/vorder":
            hid = set(SETTINGS.get("vhidden") or [])
            items = [{"key": k, "label": (VTYPE.get(k) or (k,))[0],
                      "hidden": k in hid} for k in vorder()]
            return self._out(200, {"ok": True, "items": items,
                                   "default": VORDER_DEF})

        if p == "/api/history":
            rows = []
            for kind in ("music", "video"):
                for r in HIST.get(kind) or []:
                    rows.append(dict(r, kind=kind))
            rows.sort(key=lambda x: x.get("at") or 0, reverse=True)
            return self._out(200, {"ok": True, "items": rows[:60],
                                   "count": {"music": len(HIST.get("music") or []),
                                             "video": len(HIST.get("video") or [])}})

        if p == "/api/conn":
            mb = (SETTINGS.get("music_base") or "").strip()
            pb = (SETTINGS.get("pansou_base") or "").strip()
            return self._out(200, {"ok": True,
                                   "music": {"base": mb, "use": music_base(), "fallback": MUSIC},
                                   "pansou": {"base": pb, "use": pansou_base(), "fallback": PANSOU}})

        if u.path == "/api/pans":
            pans = SETTINGS.setdefault("pans", {})
            out = {}
            if TR_READY:
                for k in TR.PROVIDERS:
                    out[k] = {"name": TR.PROVIDERS[k],
                              "set": bool((pans.get(k) or "").strip()),
                              "dir": pans.get(k + "_dir") or ""}
            return self._out(200, {"ok": True, "ready": TR_READY, "providers": out})

        if p == "/api/lib/list":
            kw = (q.get("q") or [""])[0]
            items = lib_scan(kw)
            return self._out(200, {"ok": True, "dir": os.path.abspath(LIB),
                                   "total": len(items), "items": items[:600]})

        if p == "/api/lyric/q":
            # 在线试听用：没什么本地文件，按 歌名/歌手/时长 去网上找同步歌词
            try:
                du = float((q.get("dur") or ["0"])[0] or 0)
            except Exception:
                du = 0
            lrc = qq_lyric((q.get("name") or [""])[0],
                           (q.get("artist") or [""])[0], du)
            return self._out(200, {"ok": bool(lrc), "lrc": lrc})

        if p == "/api/lib/lyric":
            src = lib_safe((q.get("p") or [""])[0])
            if not src:
                return self._out(404, {"ok": False, "err": "文件不存在"})
            return self._out(200, {"ok": True, "lrc": lib_lyric(src)})

        if p == "/api/lib/cover":
            src = lib_safe((q.get("p") or [""])[0])
            cv = id3_cover(src) if src else None
            if not cv:
                return self._out(404, b"", "image/png")
            return self._out(200, cv[1], cv[0])

        if p == "/api/cover/find":
            # 音频里没内嵌封面时：按歌名+歌手在线找专辑封面，缓存到 /config/covers
            # key= 有就给一个稳定的缓存键（本地曲目用文件名），避免同名不同版本串图
            nm = (q.get("name") or [""])[0]
            ar = (q.get("artist") or [""])[0]
            kd = (q.get("key") or [""])[0]
            cvf = qq_cover(nm, ar, kd)
            if not cvf:
                return self._out(404, b"", "image/png")
            try:
                with open(cvf, "rb") as f:
                    data = f.read()
            except Exception:
                return self._out(404, b"", "image/png")
            return self._out(200, data, "image/jpeg")

        if p == "/api/lib/stream":
            src = lib_safe((q.get("p") or [""])[0])
            if not src:
                return self._out(404, {"ok": False, "err": "文件不存在"})
            return self._stream(src)

        if p == "/api/preview":
            # 下载前先听：把 go-music-dl 的取流地址转给浏览器，不落盘
            # 带上 Range 一起转发，这样试听时进度条也能拖动
            u = (q.get("u") or [""])[0]
            if not u.startswith("/music/download"):
                return self._out(400, {"ok": False, "err": "地址不对"})
            url = music_base() + u
            rng = self.headers.get("Range")
            hdrs = {"User-Agent": "MediaHub/1.0"}
            if rng:
                hdrs["Range"] = rng
            try:
                req = urllib.request.Request(url, headers=hdrs)
                r = urllib.request.urlopen(req, timeout=120)
            except urllib.error.HTTPError as e:
                if e.code == 416:
                    self.send_response(416)
                    self.send_header("Content-Range",
                                     e.headers.get("Content-Range") or "bytes */*")
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                return self._out(502, {"ok": False, "err": str(e)[:160]})
            except Exception as e:
                return self._out(502, {"ok": False, "err": str(e)[:160]})
            code = getattr(r, "status", 200) or 200
            ctype = r.headers.get("Content-Type") or "audio/mpeg"
            self.send_response(206 if code == 206 else 200)
            self.send_header("Content-Type", ctype)
            cr = r.headers.get("Content-Range")
            if cr:
                self.send_header("Content-Range", cr)
            size = r.headers.get("Content-Length")
            if size:
                self.send_header("Content-Length", size)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                while True:
                    chunk = r.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except Exception:
                pass
            return

        return self._out(404, {"error": "not found"})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            body = {}

        if u.path == "/api/lib/del":
            # 删除本地曲目：不真删，移到 /music/.trash，同名歌词一起走，误删还能捞回来
            src = lib_safe(body.get("n") or "")
            if not src:
                return self._out(200, {"ok": False, "err": "文件不存在"})
            trash = os.path.join(os.path.abspath(LIB), ".trash")
            try:
                os.makedirs(trash, exist_ok=True)
                ts_ = int(time.time())
                moved = []
                for path in (src, os.path.splitext(src)[0] + ".lrc"):
                    if not os.path.exists(path):
                        continue
                    base = os.path.basename(path)
                    dst = os.path.join(trash, base)
                    if os.path.exists(dst):
                        stem, ext = os.path.splitext(base)
                        dst = os.path.join(trash, "%s-%d%s" % (stem, ts_, ext))
                    shutil.move(path, dst)
                    moved.append(base)
                return self._out(200, {"ok": True, "moved": moved, "trash": trash})
            except Exception as e:
                return self._out(200, {"ok": False, "err": str(e)[:160]})

        if u.path == "/api/dl/music":
            t = new_task("music", "%s - %s" % (body.get("artist") or "?", body.get("name")))
            threading.Thread(target=lambda: music_download(t, body), daemon=True).start()
            return self._out(200, {"ok": True, "id": t["id"]})

        if u.path == "/api/targets":
            act = body.get("action")
            if act == "save":
                ts = targets()
                tid = body.get("id")
                item = find_target(tid) if tid else None
                if item is None:
                    tid = str(int(time.time() * 1000))[-8:]
                    item = {"id": tid, "enabled": True, "default": not ts}
                    ts.append(item)
                for k in ("kind", "name", "base", "user", "path", "enabled"):
                    if k in body:
                        item[k] = body[k]
                if body.get("pass") and body["pass"] != "********":
                    item["pass"] = body["pass"]
                if body.get("default"):
                    for t in ts:
                        t["default"] = (str(t["id"]) == str(tid))
                item.pop("token", None)
                save_cfg()
                ensure_default()
                return self._out(200, {"ok": True, "id": tid})
            if act == "del":
                SETTINGS["targets"] = [t for t in targets()
                                       if str(t.get("id")) != str(body.get("id"))]
                save_cfg()
                ensure_default()
                return self._out(200, {"ok": True})
            if act == "default":
                for t in targets():
                    t["default"] = (str(t["id"]) == str(body.get("id")))
                save_cfg()
                ensure_default()
                return self._out(200, {"ok": True})
            if act == "test":
                tg = find_target(body.get("id"))
                if not tg:
                    return self._out(200, {"ok": False, "msg": "目标不存在"})
                try:
                    ok, msg = target_test(tg)
                    save_cfg()
                    return self._out(200, {"ok": ok, "msg": msg})
                except Exception as e:
                    return self._out(200, {"ok": False, "msg": "连接失败：%s" % str(e)[:120]})
            return self._out(400, {"error": "unknown action"})

        if u.path == "/api/dl/video":
            url = (body.get("url") or "").strip()
            title = (body.get("title") or "影片").strip()
            tg = find_target(body.get("target")) if body.get("target") else default_target()
            t = new_task("video", title)
            if not tg:
                upd(t, status="failed",
                    msg="还没配下载目标：去「设置 → 下载目标」加一个 CloudDrive2 / OpenList / qB / aria2")
                return self._out(200, {"ok": False, "id": t["id"],
                                       "err": "未配置下载目标"})

            def run():
                upd(t, msg="正在提交到 %s …" % (tg.get("name") or tg.get("kind")))
                try:
                    msg = target_submit(tg, url, title)
                    upd(t, status="done", msg=msg)
                    hist_add("video", vkey(url), title, msg)
                except Exception as e:
                    upd(t, status="failed", msg=str(e)[:160])
            threading.Thread(target=run, daemon=True).start()
            return self._out(200, {"ok": True, "id": t["id"]})

        if u.path == "/api/dl/save":
            url = (body.get("url") or "").strip()
            code = (body.get("code") or "").strip()
            title = (body.get("title") or "网盘文件").strip()
            t = new_task("save", title)
            pans = SETTINGS.setdefault("pans", {})
            prov = TR.detect(url) if TR_READY else ""
            if prov and (pans.get(prov) or "").strip():
                ck = (pans.get(prov) or "").strip()
                tgt = (pans.get(prov + "_dir") or "").strip()

                def run_bi():
                    upd(t, msg="正在转存到 %s …" % prov)
                    try:
                        upd(t, status="done", msg=TR.run(prov, ck, url, code, tgt))
                        hist_add("video", vkey(url), title, "已转存到「%s」" % TR.PROVIDERS.get(prov, prov))
                    except Exception as e:
                        upd(t, status="failed", msg=str(e)[:200])
                threading.Thread(target=run_bi, daemon=True).start()
                return self._out(200, {"ok": True, "id": t["id"], "via": "builtin"})
            if prov:
                upd(t, status="failed",
                    msg="这个链接要存进「%s」，先去「设置 → 转存」填一次账号就能用"
                        % TR.PROVIDERS.get(prov, "网盘"))
                return self._out(200, {"ok": False, "id": t["id"],
                                       "err": "这个链接要存进「%s」，先去「设置 → 转存」填一次账号就能用"
                                              % TR.PROVIDERS.get(prov, "网盘")})
            tg = find_target(body.get("target")) if body.get("target") else None
            if not tg:
                for t2 in targets():
                    if t2.get("kind") == "cloudsaver" and t2.get("enabled", True):
                        tg = t2
                        break
            if not tg:
                low = (url or "").lower()
                known = ""
                for dom, nm in (("pan.baidu.com", "百度网盘"),
                                ("yun.baidu.com", "百度网盘"),
                                ("cloud.189.cn", "天翼云盘"),
                                ("aliyundrive", "阿里云盘"),
                                ("alipan.com", "阿里云盘"),
                                ("pan.xunlei.com", "迅雷云盘"),
                                ("123pan", "123 网盘")):
                    if dom in low:
                        known = nm
                        break
                if known:
                    m2 = "「%s」还没接一键转存，点「打开」手动存就行" % known
                else:
                    m2 = "这个链接暂时认不出是哪个网盘，点「打开」手动存就行"
                upd(t, status="failed", msg=m2)
                return self._out(200, {"ok": False, "id": t["id"], "err": m2})

            def run_save():
                upd(t, msg="正在转存 …")
                try:
                    upd(t, status="done", msg=cs_save(tg, url, code, title))
                    hist_add("video", vkey(url), title, "已转存")
                except Exception as e:
                    upd(t, status="failed", msg=str(e)[:200])
            threading.Thread(target=run_save, daemon=True).start()
            return self._out(200, {"ok": True, "id": t["id"], "via": "cloudsaver"})

        if u.path == "/api/pans/save":
            pans = SETTINGS.setdefault("pans", {})
            for k in list(body.keys()):
                if k.endswith("_dir"):
                    pans[k] = (body.get(k) or "").strip()
                elif k in ("quark", "uc", "115", "tianyi", "pan123", "baidu"):
                    v = (body.get(k) or "").strip()
                    if v and v != "********":
                        pans[k] = v
                    elif v == "":
                        pans.pop(k, None)
            save_cfg()
            return self._out(200, {"ok": True})

        if u.path == "/api/settings":
            SETTINGS["tg_token"] = (body.get("tg_token") or "").strip()
            SETTINGS["tg_chat"] = (body.get("tg_chat") or "").strip()
            save_cfg()
            return self._out(200, {"ok": True})

        if u.path == "/api/history":
            act = body.get("action") or "del"
            if act == "clear":
                HIST["music"] = []
                HIST["video"] = []
                _hist_save()
                return self._out(200, {"ok": True})
            kind = body.get("kind") or ""
            key = body.get("key") or ""
            if kind in HIST and key:
                HIST[kind][:] = [r for r in HIST[kind] if r.get("key") != key]
                _hist_save()
            return self._out(200, {"ok": True})

        if u.path == "/api/vorder":
            seq = body.get("order") or []
            if not isinstance(seq, list):
                seq = []
            SETTINGS["vorder"] = [k for k in seq if k in VORDER_DEF]
            hid = body.get("hidden")
            if isinstance(hid, list):
                SETTINGS["vhidden"] = [k for k in hid if k in VORDER_DEF]
            save_cfg()
            hset = set(SETTINGS.get("vhidden") or [])
            items = [{"key": k, "label": (VTYPE.get(k) or (k,))[0],
                      "hidden": k in hset} for k in vorder()]
            return self._out(200, {"ok": True, "items": items})

        if u.path == "/api/conn":
            SETTINGS["music_base"] = (body.get("music_base") or "").strip().rstrip("/")
            SETTINGS["pansou_base"] = (body.get("pansou_base") or "").strip().rstrip("/")
            save_cfg()
            return self._out(200, {"ok": True, "music": music_base(), "pansou": pansou_base()})

        if u.path == "/api/conn/test":
            which = (body.get("which") or "both").strip()
            out = {}
            if which in ("music", "both"):
                base = music_base()
                try:
                    http_get(base + "/music/style.css", timeout=6, raw=True)
                    out["music"] = {"ok": True, "base": base}
                except Exception as e:
                    out["music"] = {"ok": False, "base": base, "err": str(e)[:90]}
            if which in ("pansou", "both"):
                base = pansou_base()
                try:
                    http_get(base + "/api/health", timeout=6)
                    out["pansou"] = {"ok": True, "base": base}
                except Exception as e:
                    out["pansou"] = {"ok": False, "base": base, "err": str(e)[:90]}
            return self._out(200, out)

        if u.path == "/api/test/tg":
            try:
                tg_send("Media Hub 测试消息 ✅", SETTINGS.get("tg_chat"))
                return self._out(200, {"ok": True})
            except Exception as e:
                return self._out(200, {"ok": False, "err": str(e)})

        return self._out(404, {"error": "not found"})


def main():
    load_cfg()
    _hist_load()
    ensure_default()
    threading.Thread(target=tg_loop, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    print("Media Hub :%d  music=%s pansou=%s lib=%s" % (PORT, music_base(), pansou_base(), LIB), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
