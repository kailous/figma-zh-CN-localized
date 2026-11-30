#!/usr/bin/env python3
"""watch_locale.py — 监视 Figma 官方英文语言包更新（稳定版 / Beta / Rspack）"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(SCRIPT_DIR)))
)

if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from sync import sync_local_pack  # noqa: E402

DEFAULT_PAGES = [
    "https://www.figma.com/",
    "https://www.figma.com/login",
    "https://www.figma.com/community",
    "https://www.figma.com/ja/",
]

AUTH_PAGES = [
    "https://www.figma.com/files/recent",
]

VARIANT_LABELS = {
    "figma_app": "稳定版 (figma_app)",
    "figma_app_beta": "Beta 版 (figma_app_beta)",
    "figma_app__rspack": "Rspack 版 (figma_app__rspack)",
}

ASSET_RE = re.compile(
    r"(?:https://www\.figma\.com/webpack-artifacts/assets/)?"
    r"(figma_app(?:_beta|__rspack)?)-([a-f0-9]{10,64})\.min\.en\.json(?:\.br)?"
)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def fetch_page(url, cookie="", timeout=20):
    headers = dict(DEFAULT_HEADERS)
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore"), resp.geturl()


def detect_variants(pages, cookie=""):
    """抓取入口页面，提取各变体最新语言包 URL。"""
    detected = {}
    errors = []

    for page_url in pages:
        try:
            html, final_url = fetch_page(page_url, cookie=cookie)
        except Exception as e:
            errors.append(f"{page_url}: {e}")
            continue

        if "/login" in final_url and "/files/" in page_url:
            errors.append(f"{page_url}: 需要有效的 FIGMA_COOKIE（已重定向到登录页）")
            continue

        for prefix, asset_hash in ASSET_RE.findall(html):
            canonical_url = (
                "https://www.figma.com/webpack-artifacts/assets/"
                f"{prefix}-{asset_hash}.min.en.json.br"
            )
            detected[prefix] = {
                "prefix": prefix,
                "hash": asset_hash,
                "url": canonical_url,
                "source_page": page_url,
            }

    return detected, errors


def fetch_variants_from_github(repo, branch="main", timeout=15):
    """从 GitHub 仓库的 .github/locale-watch-state.json 读取云端检测结果。"""
    state_url = (
        f"https://raw.githubusercontent.com/{repo}/{branch}/"
        f".github/locale-watch-state.json?t={int(time.time())}"
    )
    req = urllib.request.Request(
        state_url,
        headers={"User-Agent": DEFAULT_HEADERS["User-Agent"], "Cache-Control": "no-cache"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    variants = data.get("variants") if isinstance(data, dict) else None
    if not isinstance(variants, dict):
        return {}, [f"{state_url}: 状态文件格式无效"]
    return variants, []


def load_state(state_file):
    if not os.path.isfile(state_file):
        return {"variants": {}, "updated_at": None}
    try:
        with open(state_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("variants"), dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"variants": {}, "updated_at": None}


def save_state(state_file, state):
    os.makedirs(os.path.dirname(os.path.abspath(state_file)), exist_ok=True)
    with open(state_file, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")


def pick_primary_variant(variants):
    """按 稳定版 > Rspack > Beta 优先级选择主同步目标。"""
    for key in ("figma_app", "figma_app__rspack", "figma_app_beta"):
        if key in variants:
            return variants[key]
    return None


def download_and_sync(variant_info, repo_dir):
    """下载指定变体 .br 包并写入 <repo_dir>/lang/en_latest.json(.br)。"""
    dest_dir = os.path.join(repo_dir, "lang")
    dest_br = os.path.join(dest_dir, "en_latest.json.br")
    dest_json = os.path.join(dest_dir, "en_latest.json")

    url = variant_info["url"]
    tmp_br = dest_br + ".tmp"
    tmp_json = dest_json + ".tmp"

    try:
        os.makedirs(dest_dir, exist_ok=True)
        headers = dict(DEFAULT_HEADERS, **{"Accept-Encoding": "br"})
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()

        with open(tmp_br, "wb") as f:
            f.write(data)

        sync_local_pack(tmp_br, tmp_br, tmp_json)
        with open(tmp_json, "r", encoding="utf-8") as f:
            en_data = json.load(f)

        os.replace(tmp_br, dest_br)
        os.replace(tmp_json, dest_json)
        return True, len(en_data), None
    except Exception as e:
        for p in (tmp_br, tmp_json):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
        return False, 0, str(e)


def count_pending_keys(repo_dir):
    """对比 lang/en_latest.json 与 lang/zh.json，统计待翻译新增字段数。"""
    en_path = os.path.join(repo_dir, "lang", "en_latest.json")
    zh_path = os.path.join(repo_dir, "lang", "zh.json")
    if not (os.path.isfile(en_path) and os.path.isfile(zh_path)):
        return None
    try:
        with open(en_path, "r", encoding="utf-8") as f:
            en_data = json.load(f)
        with open(zh_path, "r", encoding="utf-8") as f:
            zh_data = json.load(f)
        return len(set(en_data.keys()) - set(zh_data.keys()))
    except (OSError, json.JSONDecodeError):
        return None


def notify_macos(title, subtitle, message):
    """通过 osascript 弹出 macOS 系统通知。"""
    def esc(text):
        return text.replace("\\", "\\\\").replace('"', '\\"')

    script = (
        f'display notification "{esc(message)}" '
        f'with title "{esc(title)}" '
        f'subtitle "{esc(subtitle)}" '
        f'sound name "Glass"'
    )
    subprocess.run(["osascript", "-e", script], check=False)


def send_webhook(webhook_url, title, markdown_body, plain_body, link_url=None):
    """兼容 Bark / Telegram / 企业微信 / 飞书 / 钉钉 / 通用 JSON Webhook。"""
    parsed = urllib.parse.urlsplit(webhook_url)
    host = parsed.netloc.lower()

    if "api.day.app" in host:
        payload = {
            "title": title,
            "body": plain_body,
            "group": "Figma-Locale",
        }
        if link_url:
            payload["url"] = link_url
    elif "api.telegram.org" in host:
        query = urllib.parse.parse_qs(parsed.query)
        chat_id = os.environ.get("TELEGRAM_CHAT_ID") or (query.get("chat_id") or [None])[0]
        payload = {"text": f"{title}\n\n{plain_body}"}
        if chat_id:
            payload["chat_id"] = chat_id
    elif "qyapi.weixin.qq.com" in host:
        payload = {
            "msgtype": "markdown",
            "markdown": {"content": f"### {title}\n{markdown_body}"},
        }
    elif "open.feishu.cn" in host or "open.larksuite.com" in host:
        payload = {
            "msg_type": "text",
            "content": {"text": f"{title}\n\n{plain_body}"},
        }
    elif "oapi.dingtalk.com" in host:
        payload = {
            "msgtype": "markdown",
            "markdown": {"title": title, "text": f"### {title}\n{markdown_body}"},
        }
    else:
        payload = {
            "title": title,
            "text": f"{title}\n\n{plain_body}",
            "content": f"{title}\n\n{plain_body}",
        }

    req = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.status


def write_github_output(outputs):
    gh_output = os.environ.get("GITHUB_OUTPUT")
    if not gh_output:
        return
    with open(gh_output, "a", encoding="utf-8") as f:
        for key, value in outputs.items():
            text = "" if value is None else str(value)
            if "\n" in text:
                delimiter = "EOF_FIGMA_LOCALE_OUTPUT"
                f.write(f"{key}<<{delimiter}\n{text}\n{delimiter}\n")
            else:
                f.write(f"{key}={text}\n")


def main():
    parser = argparse.ArgumentParser(description="监视 Figma 官方英文语言包更新")
    parser.add_argument(
        "--state-file",
        default=os.path.join(PROJECT_ROOT, ".cache", "locale_watch_state.json"),
        help="状态记录文件路径",
    )
    parser.add_argument(
        "--repo-dir",
        default=PROJECT_ROOT,
        help="本地项目根目录（用于 --sync 写入 lang/en_latest.json）",
    )
    parser.add_argument(
        "--from-github",
        action="store_true",
        help="从 GitHub 仓库的 .github/locale-watch-state.json 读取最新状态（无需本地 FIGMA_COOKIE）",
    )
    parser.add_argument(
        "--github-repo",
        default="kailous/figma-zh-CN-localized",
        help="配合 --from-github 使用的 GitHub 仓库（owner/repo）",
    )
    parser.add_argument(
        "--github-branch",
        default="main",
        help="配合 --from-github 使用的分支名",
    )
    parser.add_argument(
        "--pages",
        nargs="+",
        help="覆盖默认扫描的 Figma 页面 URL 列表",
    )
    parser.add_argument(
        "--sync",
        action="store_true",
        help="检测到更新时自动下载并覆盖 lang/en_latest.json(.br)",
    )
    parser.add_argument(
        "--notify-macos",
        action="store_true",
        help="检测到更新时发送 macOS 系统通知",
    )
    parser.add_argument(
        "--webhook-url",
        default=os.environ.get("FIGMA_WEBHOOK_URL", ""),
        help="Webhook 推送地址（也可通过环境变量 FIGMA_WEBHOOK_URL 提供）",
    )
    parser.add_argument(
        "--cookie",
        default=os.environ.get("FIGMA_COOKIE", ""),
        help="已登录 Figma 的 Cookie（也可通过环境变量 FIGMA_COOKIE 提供）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅检测并打印结果，不写入状态文件、不同步、不发通知",
    )
    args = parser.parse_args()

    if args.from_github:
        try:
            detected, errors = fetch_variants_from_github(
                args.github_repo, branch=args.github_branch
            )
        except Exception as e:
            detected, errors = {}, [f"读取 GitHub 状态失败: {e}"]
    else:
        pages_env = os.environ.get("FIGMA_WATCH_PAGES", "").strip()
        if args.pages:
            pages = args.pages
        elif pages_env:
            pages = pages_env.split()
        elif args.cookie:
            pages = AUTH_PAGES + DEFAULT_PAGES
        else:
            pages = DEFAULT_PAGES

        detected, errors = detect_variants(pages, cookie=args.cookie)

    for err in errors:
        print(f"⚠️ 抓取失败: {err}", file=sys.stderr)

    if not detected:
        print(
            "❌ 未检测到 figma_app 语言包链接。"
            + ("" if (args.cookie or args.from_github) else "（公开页当前不再内联 figma_app 地址，请配置 FIGMA_COOKIE 后探测 /files/recent）")
        )
        write_github_output({"found": "false", "changed": "false"})
        sys.exit(0 if errors else 1)

    prev_state = load_state(args.state_file)
    prev_variants = prev_state.get("variants", {})

    changes = []
    for key in ("figma_app", "figma_app_beta", "figma_app__rspack"):
        if key not in detected:
            continue
        cur = detected[key]
        old = prev_variants.get(key)
        if not old or old.get("hash") != cur["hash"]:
            changes.append((key, old, cur))

    print("🔍 检测结果:")
    for key, info in detected.items():
        label = VARIANT_LABELS.get(key, key)
        mark = "🆕" if any(c[0] == key for c in changes) else "✅"
        print(f"  {mark} {label}: {info['url']}")

    primary = pick_primary_variant(detected)
    synced_url = prev_state.get("synced_url")
    should_sync = (
        args.sync and not args.dry_run and primary
        and (
            primary["url"] != synced_url
            or not all(
                os.path.isfile(os.path.join(args.repo_dir, "lang", filename))
                for filename in ("en_latest.json", "en_latest.json.br")
            )
        )
    )

    if not changes and not should_sync:
        print("😴 所有已捕获变体均无更新。")
        write_github_output({
            "found": "true",
            "changed": "false",
            "stable_url": detected.get("figma_app", {}).get("url", ""),
            "beta_url": detected.get("figma_app_beta", {}).get("url", ""),
            "rspack_url": detected.get("figma_app__rspack", {}).get("url", ""),
        })
        return

    sync_ok = False
    pending_count = None
    sync_err = None

    if should_sync:
        print(f"\n⬇️ 正在同步主语言包: {primary['url']}")
        sync_ok, total_keys, sync_err = download_and_sync(primary, args.repo_dir)
        if sync_ok:
            synced_url = primary["url"]
            pending_count = count_pending_keys(args.repo_dir)
            print(f"  ✅ 已更新 {os.path.join(args.repo_dir, 'lang', 'en_latest.json')}（共 {total_keys} 个 key，待翻译新增 {pending_count} 个）")
        else:
            print(f"  ❌ 同步失败: {sync_err}", file=sys.stderr)

    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    md_lines = [f"检测到 {len(changes)} 个 Figma 官方英文语言包变体更新："]
    plain_lines = []
    for key, old, cur in changes:
        label = VARIANT_LABELS.get(key, key)
        old_hash = old["hash"] if old else "无记录"
        md_lines.append(f"- **{label}**: `{old_hash}` → `{cur['hash']}`\n  - {cur['url']}")
        plain_lines.append(f"{label}: {cur['hash']} (旧: {old_hash})\n{cur['url']}")

    if pending_count is not None:
        md_lines.append(f"\n**待翻译新增字段**: `{pending_count}` 个")
        plain_lines.append(f"待翻译新增字段: {pending_count} 个")
    md_lines.append(f"\n**检测时间**: {now_utc}")

    markdown_body = "\n".join(md_lines)
    plain_body = "\n\n".join(plain_lines)
    title = "Figma 官方语言包已更新"

    if not args.dry_run and (changes or sync_ok):
        new_variants = dict(prev_variants)
        new_variants.update(detected)
        new_state = {"variants": new_variants, "updated_at": now_utc}
        if synced_url:
            new_state["synced_url"] = synced_url
        save_state(args.state_file, new_state)

        if args.notify_macos and sys.platform == "darwin":
            first_key, _, first_cur = changes[0] if changes else (primary["prefix"], None, primary)
            subtitle = VARIANT_LABELS.get(first_key, first_key)
            if sync_ok:
                msg = f"已下载新包 {first_cur['hash']}（待翻译 {pending_count} 项）"
            elif sync_err:
                msg = f"发现新包 {first_cur['hash']}，自动同步失败，请在终端手动同步"
            else:
                msg = f"新 hash: {first_cur['hash']}"
            notify_macos(title, subtitle, msg)

        if args.webhook_url and changes:
            try:
                status = send_webhook(
                    args.webhook_url,
                    title,
                    markdown_body,
                    plain_body,
                    link_url=primary["url"] if primary else None,
                )
                print(f"📨 Webhook 推送成功 (HTTP {status})")
            except Exception as e:
                print(f"⚠️ Webhook 推送失败: {e}", file=sys.stderr)

    write_github_output({
        "found": "true",
        "changed": "true" if changes else "false",
        "changed_variants": ",".join(c[0] for c in changes),
        "primary_url": primary["url"] if primary else "",
        "stable_url": detected.get("figma_app", {}).get("url", ""),
        "beta_url": detected.get("figma_app_beta", {}).get("url", ""),
        "rspack_url": detected.get("figma_app__rspack", {}).get("url", ""),
        "pending_count": "" if pending_count is None else str(pending_count),
        "synced": "true" if sync_ok else "false",
        "summary_md": markdown_body,
    })


if __name__ == "__main__":
    main()
