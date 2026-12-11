import hashlib
import json
import os
import re
import time
from urllib.parse import urljoin
import urllib.error
import urllib.request


STATE_FILE = "state.json"
CONFIG_FILE = "config.json"


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def fetch_text(url, timeout=20):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
        ),
        "Accept-Language": "ja-JP,ja;q=0.9,en;q=0.8",
    }
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        charset = resp.headers.get_content_charset() or "utf-8"
        try:
            return raw.decode(charset, errors="replace")
        except LookupError:
            return raw.decode("utf-8", errors="replace")


def html_to_text(html):
    text = re.sub(r"<script.*?>.*?</script>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<style.*?>.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def send_ntfy(title, message, click_url=None):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    server = (os.environ.get("NTFY_SERVER") or "https://ntfy.sh").strip().rstrip("/")
    token = os.environ.get("NTFY_TOKEN", "").strip()

    if not topic:
        print("NTFY_TOPIC が未設定のため通知をスキップしました。")
        return

    url = f"{server}/{topic}"
    headers = {
        "Title": title.encode("utf-8"),
        "Priority": "high",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if click_url:
        headers["Click"] = click_url

    req = urllib.request.Request(
        url,
        data=message.encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"通知送信成功: {title} (status={resp.status})")
    except urllib.error.URLError as e:
        print(f"通知送信エラー: {e}")


def check_target(target, state):
    name = target.get("name", "名称未設定")
    url = target.get("url", "").strip()
    if not url:
        return

    keywords = target.get("keywords", [])
    negative_keywords = target.get("negative_keywords", [])
    mode = target.get("mode", "keyword")

    html = fetch_text(url)
    text = html_to_text(html)

    if mode == "change":
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        prev_digest = state.get(url, {}).get("digest")
        state[url] = {"digest": digest, "updated_at": int(time.time())}
        if prev_digest and prev_digest != digest:
            send_ntfy(
                title=f"ページ更新検知: {name}",
                message=f"{name} のページ内容に変化がありました。",
                click_url=url,
            )
        return

    matched = []
    for kw in keywords:
        if kw and kw in text:
            matched.append(kw)

    blocked = any(nkw and nkw in text for nkw in negative_keywords)
    signature = f"{','.join(sorted(matched))}|blocked={blocked}"
    prev_sig = state.get(url, {}).get("signature")

    state[url] = {
        "signature": signature,
        "matched": matched,
        "updated_at": int(time.time()),
    }

    if matched and not blocked and signature != prev_sig:
        kw_str = " / ".join(matched)
        send_ntfy(
            title=f"入荷・予約検知: {name}",
            message=f"キーワード一致: {kw_str}\n{url}",
            click_url=urljoin(url, ""),
        )


def main():
    config = load_json(CONFIG_FILE, {"targets": []})
    state = load_json(STATE_FILE, {})
    targets = config.get("targets", [])

    if not targets:
        print("config.json に監視対象 (targets) がありません。テスト通知を確認します。")
        if os.environ.get("TEST_NOTIFY") == "1":
            send_ntfy(
                title="アイカツ！レーダー テスト通知",
                message="GitHub Actions と ntfy の連携テストです。",
            )
        return

    for target in targets:
        t_name = target.get("name", "不明")
        try:
            check_target(target, state)
            print(f"確認完了: {t_name}")
        except Exception as e:
            print(f"確認失敗 ({t_name}): {e}")

    save_json(STATE_FILE, state)


if __name__ == "__main__":
    main()
