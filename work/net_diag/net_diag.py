# -*- coding: utf-8 -*-
"""ZZ-P2-005R2：网络连通性诊断（无密钥、无图片、不调用模型推理接口）。

只做三件事：
  1. 通过系统默认代理（urllib 自动读取 Windows 代理设置）访问元数据端点；
  2. 显式绕过代理直连同一端点（仅本次进程内，不修改任何系统配置）；
  3. 直连 TLS 握手，检查协议版本、证书链与有效期。

安全约束：若检测到 ZH_GEMINI_API_KEY 存在则立即退出；不关闭证书校验。
"""
import json
import os
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request

HOST = "generativelanguage.googleapis.com"
URL = "https://%s/v1beta/models" % HOST  # 元数据列表端点，非推理接口


def out(label, value):
    print("%-28s %s" % (label, value))


def try_get(opener, tag):
    t0 = time.time()
    try:
        with opener.open(URL, timeout=25) as resp:
            body = resp.read(400).decode("utf-8", "replace")
            out(tag + " http_status", resp.status)
            out(tag + " server_date", resp.headers.get("Date"))
            out(tag + " body_head", body[:160].replace("\n", " "))
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read(400).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            body = ""
        out(tag + " http_status", exc.code)
        out(tag + " server_date", exc.headers.get("Date") if exc.headers else None)
        out(tag + " body_head", body[:160].replace("\n", " "))
    except Exception as exc:  # noqa: BLE001
        out(tag + " error", "%s: %s" % (type(exc).__name__, exc))
    out(tag + " elapsed_sec", round(time.time() - t0, 3))


def tls_direct():
    try:
        ip = socket.gethostbyname(HOST)
        out("dns_resolved_ip", ip)
    except Exception as exc:  # noqa: BLE001
        out("dns_error", "%s: %s" % (type(exc).__name__, exc))
        return
    ctx = ssl.create_default_context()  # 默认校验，不关闭证书验证
    t0 = time.time()
    try:
        with socket.create_connection((ip, 443), timeout=25) as sock:
            with ctx.wrap_socket(sock, server_hostname=HOST) as tls:
                out("tls_version", tls.version())
                out("tls_cipher", tls.cipher()[0] if tls.cipher() else None)
                cert = tls.getpeercert()
                out("cert_subject", cert.get("subject"))
                out("cert_issuer", cert.get("issuer"))
                out("cert_notBefore", cert.get("notBefore"))
                out("cert_notAfter", cert.get("notAfter"))
                out("tls_handshake_ok", True)
    except Exception as exc:  # noqa: BLE001
        out("tls_error", "%s: %s" % (type(exc).__name__, exc))
    out("tls_elapsed_sec", round(time.time() - t0, 3))


def main():
    if os.environ.get("ZH_GEMINI_API_KEY"):
        print("拒绝执行：检测到 ZH_GEMINI_API_KEY，网络诊断不得携带密钥")
        return 2
    out("env_key_present", False)
    out("local_time", time.strftime("%Y-%m-%d %H:%M:%S %z"))
    out("python", sys.version.split()[0])
    out("openssl", ssl.OPENSSL_VERSION)
    out("urllib_getproxies", json.dumps(urllib.request.getproxies(), ensure_ascii=False))
    print("--- A. 默认（走系统代理） ---")
    try_get(urllib.request.build_opener(), "via_system_proxy")
    print("--- B. 显式绕过代理（仅本进程） ---")
    try_get(urllib.request.build_opener(urllib.request.ProxyHandler({})), "direct")
    print("--- C. 直连 TLS 握手与证书 ---")
    tls_direct()
    return 0


if __name__ == "__main__":
    sys.exit(main())
