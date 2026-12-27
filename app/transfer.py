# -*- coding: utf-8 -*-
"""Media Hub 内置网盘转存引擎（不依赖 CloudSaver 等任何外部服务）

支持：夸克 / UC、115、天翼、123、百度
每家只需要在设置页填一次自己账号的 cookie。
"""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


class TransferError(Exception):
    pass


def _req(url, method="GET", data=None, headers=None, timeout=45, with_headers=False):
    hd = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    if headers:
        hd.update(headers)
    body = None
    if data is not None:
        if isinstance(data, dict):
            body = json.dumps(data).encode()
            hd.setdefault("Content-Type", "application/json")
        elif isinstance(data, str):
            body = data.encode()
            hd.setdefault("Content-Type", "application/x-www-form-urlencoded")
        else:
            body = data
    req = urllib.request.Request(url, data=body, headers=hd, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            hs = r.headers
    except Exception as e:
        raise TransferError("请求失败：%s" % str(e)[:120])
    try:
        out = json.loads(raw)
    except Exception:
        out = {"_raw": raw[:400]}
    if with_headers:
        return out, hs
    return out


def _cookie_str(v):
    return (v or "").strip()


# ======================= 夸克 / UC =======================
QUARK_HOST = {"quark": "https://drive-pc.quark.cn", "uc": "https://pc-api.uc.cn"}


def _quark_stoken(host, cookie, pwd_id, passcode):
    r = _req(host + "/1/clouddrive/share/sharepage/token?pr=ucpro&fr=pc",
             "POST", {"pwd_id": pwd_id, "passcode": passcode or ""},
             {"Cookie": cookie, "Referer": "https://pan.quark.cn/"})
    if r.get("code") != 0 or not (r.get("data") or {}).get("stoken"):
        raise TransferError("夸克取 stoken 失败：%s" % (r.get("message") or r.get("code")))
    return r["data"]["stoken"]


def _quark_list(host, cookie, pwd_id, stoken, pdir_fid="0"):
    qs = urllib.parse.urlencode({
        "pr": "ucpro", "fr": "pc", "pwd_id": pwd_id, "stoken": stoken,
        "pdir_fid": pdir_fid, "force": 0, "_page": 1, "_size": 100, "_fetch_banner": 0,
    })
    r = _req(host + "/1/clouddrive/share/sharepage/detail?" + qs, "GET", None,
             {"Cookie": cookie, "Referer": "https://pan.quark.cn/"})
    if r.get("code") != 0:
        raise TransferError("夸克读分享目录失败：%s" % (r.get("message") or r.get("code")))
    return (r.get("data") or {}).get("list") or []


def _quark_walk(host, cookie, pwd_id, stoken, pdir_fid, depth=0, acc=None):
    acc = acc if acc is not None else {"fid": [], "tok": []}
    if depth > 4:
        return acc
    for it in _quark_list(host, cookie, pwd_id, stoken, pdir_fid):
        acc["fid"].append(it.get("fid"))
        acc["tok"].append(it.get("share_fid_token"))
        if it.get("dir") and it.get("fid"):
            try:
                _quark_walk(host, cookie, pwd_id, stoken, it["fid"], depth + 1, acc)
            except TransferError:
                pass
    return acc


def quark_save(cookie, url, code, target_dir="0", provider="quark"):
    host = QUARK_HOST.get(provider, QUARK_HOST["quark"])
    m = re.search(r"/(?:s|share)/([0-9a-zA-Z]+)", url)
    if not m:
        raise TransferError("夸克链接格式不认识：%s" % url[:80])
    pwd_id = m.group(1)
    if not code:
        mm = re.search(r"[?&]pwd=([0-9a-zA-Z]+)", url)
        code = mm.group(1) if mm else ""
    stoken = _quark_stoken(host, cookie, pwd_id, code)
    acc = _quark_walk(host, cookie, pwd_id, stoken, "0")
    if not acc["fid"]:
        raise TransferError("分享里没读到文件（可能已失效或需要提取码）")
    payload = {
        "fid_list": acc["fid"], "fid_token_list": acc["tok"],
        "to_pdir_fid": str(target_dir or "0"), "pwd_id": pwd_id,
        "stoken": stoken, "pdir_fid": "0", "scene": "link",
    }
    r = _req(host + "/1/clouddrive/share/sharepage/save?pr=ucpro&fr=pc", "POST",
             payload, {"Cookie": cookie, "Referer": "https://pan.quark.cn/"})
    if r.get("code") != 0:
        raise TransferError("夸克保存失败：%s" % (r.get("message") or r.get("code")))
    tid = (r.get("data") or {}).get("task_id")
    for _ in range(20):
        if not tid:
            break
        time.sleep(1.2)
        t = _req(host + "/1/clouddrive/task?pr=ucpro&fr=pc&task_id=%s&retry_index=0" % tid,
                 "GET", None, {"Cookie": cookie})
        st = (t.get("data") or {}).get("status")
        if st == 2:
            break
    return "已转存 %d 项到夸克" % len(acc["fid"])


# ======================= 115 =======================
def _115_codes(url):
    m = re.search(r"115(?:cdn)?\.com/s/([0-9a-zA-Z]+)", url)
    if not m:
        raise TransferError("115 链接格式不认识：%s" % url[:80])
    share_code = m.group(1)
    rcode = ""
    mm = re.search(r"[?&](?:password|pwd)=([0-9a-zA-Z]+)", url)
    if mm:
        rcode = mm.group(1)
    return share_code, rcode


def save115(cookie, url, code, target_cid="0"):
    share_code, rcode = _115_codes(url)
    if code:
        rcode = code
    hd = {"Cookie": cookie, "Referer": "https://115.com/"}
    qs = urllib.parse.urlencode({"share_code": share_code, "receive_code": rcode,
                                "offset": 0, "limit": 100})
    r = _req("https://webapi.115.com/share/snap?" + qs, "GET", None, hd)
    if not r.get("state"):
        raise TransferError("115 读取分享失败：%s" % (r.get("error") or r.get("message") or "已失效/需提取码"))
    data = r.get("data") or {}
    files = data.get("list") or []
    if not files:
        raise TransferError("115 分享里没读到文件")
    cid = str(files[0].get("cid") or files[0].get("fid") or "")
    sid = str(files[0].get("s") or files[0].get("sid") or files[0].get("share_id") or "")
    form = urllib.parse.urlencode({
        "cid": cid, "sid": sid, "share_code": share_code,
        "receive_code": rcode, "from": "share", "pid": str(target_cid or "0"),
    })
    r2 = _req("https://webapi.115.com/share/receive", "POST", form, hd)
    if not r2.get("state"):
        raise TransferError("115 转存失败：%s" % (r2.get("error") or r2.get("message") or "未知"))
    return "已转存到 115"


# ======================= 百度网盘 =======================
BAIDU_ERR = {
    2: "需要先输提取码（把提取码填进链接里，或在弹窗里填）",
    -6: "登录状态（bdstoken）无效，重新复制一份 Cookie",
    -9: "读不到分享内容（提取码没生效，或这份分享已失效）",
    12: "转存失败：分享已取消、文件已过期，或网盘空间不够",
    -33: "分享链接已失效或已被删除",
    105: "这个账号没登录，Cookie 不完整",
}


def _baidu_bdstoken(cookie):
    r = _req("https://pan.baidu.com/api/gettemplatevariable"
             "?fields=%5B%22bdstoken%22%5D&channel=chunlei&web=1"
             "&app_id=250528&clienttype=0", "GET", None,
             {"Cookie": cookie, "Referer": "https://pan.baidu.com/disk/home"})
    return str(((r.get("result") or {}).get("bdstoken") or "")).strip()


def _baidu_sekey(cookie):
    m = re.search(r"(?:^|;\s*)BDCLND=([^;]+)", cookie)
    if not m:
        return ""
    return urllib.parse.unquote(m.group(1))


def _baidu_err(r, what):
    e = r.get("errno")
    if e == 0:
        return None
    return TransferError("%s：%s" % (what, BAIDU_ERR.get(e, "errno=%s %s" % (e, str(r.get("error_msg") or ""))[:80])))


def _baidu_shared(cookie, url):
    """解析分享页，拿 surl / shareid / share_uk"""
    m = re.search(r"(?:pan|yun)\.baidu\.com/s/([0-9a-zA-Z_-]+)", url)
    if not m:
        raise TransferError("百度链接格式不认识：%s" % url[:80])
    tag = m.group(1)
    surl = tag[1:] if tag.startswith("1") else tag
    page_url = "https://pan.baidu.com/s/" + tag
    hd = {"Cookie": cookie, "Referer": "https://pan.baidu.com/",
          "Accept": "text/html,application/xhtml+xml,*/*"}
    req = urllib.request.Request(page_url, headers=dict(hd, **{"User-Agent": UA}))
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            html = r.read().decode("utf-8", "replace")
            final = r.geturl()
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            raise TransferError("这个百度分享链接打不开（链接错了或已失效）")
        if e.code in (403, 302):
            raise TransferError("百度挡住了这次请求，Cookie 可能不完整（要整段复制）")
        raise TransferError("百度分享页打不开：HTTP %s" % e.code)
    except Exception as e:
        raise TransferError("百度分享页打不开：%s" % str(e)[:100])
    mm = re.search(r"[?&]surl=([0-9a-zA-Z_-]+)", final)
    if mm:
        surl = mm.group(1)
    sid = re.search(r'"shareid"\s*:\s*(\d+)', html)
    uk = re.search(r'"share_uk"\s*:\s*"?(\d+)"?', html) or \
        re.search(r'"uk"\s*:\s*"?(\d+)"?', html)
    return surl, (sid.group(1) if sid else ""), (uk.group(1) if uk else "")


def _baidu_verify(cookie, surl, code):
    """验证提取码，顺便把响应里新发的 BDCLND（sekey）取出来"""
    if not code:
        return ""
    ts = int(time.time() * 1000)
    qs = urllib.parse.urlencode({
        "surl": surl, "t": ts, "channel": "chunlei", "web": "1",
        "app_id": "250528", "bdstoken": "", "clienttype": "0"})
    form = urllib.parse.urlencode({
        "pwd": code, "vcode": "", "vcode_str": "", "t": ts,
        "channel": "chunlei", "web": "1", "app_id": "250528"})
    r, hs = _req("https://pan.baidu.com/share/verify?" + qs, "POST", form,
                 {"Cookie": cookie, "Referer": "https://pan.baidu.com/"}, with_headers=True)
    e = _baidu_err(r, "提取码验证没通过")
    if e:
        raise e
    for sc in (hs.get_all("Set-Cookie") or []):
        m = re.search(r"BDCLND=([^;]+)", sc)
        if m:
            return urllib.parse.unquote(m.group(1))
    return ""


def baidu_save(cookie, url, code, target_dir=""):
    cookie = _cookie_str(cookie)
    if "BDUSS" not in cookie:
        raise TransferError("百度这边要整段 Cookie（里面得有 BDUSS=…），只填账号密码不行")
    if not code:
        mm = re.search(r"[?&]pwd=([0-9a-zA-Z]{4})", url)
        code = mm.group(1) if mm else ""
    tk = _baidu_bdstoken(cookie)
    sekey = _baidu_sekey(cookie)
    surl, shareid, uk = _baidu_shared(cookie, url)
    if not (shareid and uk):
        if not code:
            raise TransferError("这个分享要提取码，把提取码一起填上再点转存")
        fresh = _baidu_verify(cookie, surl, code)
        if fresh:
            sekey = fresh
            if "BDCLND=" not in cookie:
                cookie = cookie + "; BDCLND=" + urllib.parse.quote(sekey, safe="")
        surl, shareid, uk = _baidu_shared(cookie, url)
        if not (shareid and uk):
            raise TransferError("百度分享页没解析到文件信息（链接失效，或 Cookie 不完整）")
    elif code:
        fresh = _baidu_verify(cookie, surl, code)
        if fresh:
            sekey = fresh
            if "BDCLND=" not in cookie:
                cookie = cookie + "; BDCLND=" + urllib.parse.quote(sekey, safe="")

    qs = urllib.parse.urlencode({
        "uk": uk, "shareid": shareid, "order": "other", "desc": "1",
        "showempty": "0", "web": "1", "page": "1", "num": "100", "dir": "/",
        "channel": "chunlei", "app_id": "250528", "bdstoken": tk,
        "root": "1", "clienttype": "0"})
    r = _req("https://pan.baidu.com/share/list?" + qs, "GET", None,
             {"Cookie": cookie, "Referer": "https://pan.baidu.com/s/1" + surl})
    e = _baidu_err(r, "百度读分享目录失败")
    if e:
        raise e
    items = r.get("list") or []
    fids = [str(it.get("fs_id")) for it in items if it.get("fs_id")]
    if not fids:
        raise TransferError("分享里没读到文件（可能已失效）")

    qs2 = urllib.parse.urlencode({
        "shareid": shareid, "from": uk, "sekey": sekey, "ondup": "newcopy",
        "async": "1", "channel": "chunlei", "web": "1", "app_id": "250528",
        "bdstoken": tk, "clienttype": "0"})
    form = urllib.parse.urlencode({
        "fsidlist": json.dumps([int(x) for x in fids]),
        "path": target_dir or "/"})
    r2 = _req("https://pan.baidu.com/share/transfer?" + qs2, "POST", form,
              {"Cookie": cookie, "Referer": "https://pan.baidu.com/s/1" + surl})
    e = _baidu_err(r2, "百度转存失败")
    if e:
        raise e
    return "已转存 %d 项到百度网盘%s" % (len(fids), " 的 " + target_dir if target_dir else "")


# ======================= 入口 =======================
PROVIDERS = {
    "quark": "夸克网盘",
    "uc": "UC 网盘",
    "115": "115 网盘",
    "baidu": "百度网盘",
}


def detect(url):
    u = (url or "").lower()
    if "quark.cn" in u:
        return "quark"
    if "uc.cn" in u:
        return "uc"
    if "115.com" in u or "115cdn" in u or "anxia.com" in u:
        return "115"
    if "pan.baidu.com" in u or "yun.baidu.com" in u:
        return "baidu"
    return ""


def run(provider, cookie, url, code="", target=""):
    if provider in ("quark", "uc"):
        return quark_save(cookie, url, code, target or "0", provider)
    if provider == "115":
        return save115(cookie, url, code, target or "0")
    if provider == "baidu":
        return baidu_save(cookie, url, code, target or "")
    raise TransferError("暂不支持的网盘：%s" % provider)
