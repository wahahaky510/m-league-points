"""LINE Messaging API へ「個人順位のスクショ＋ダッシュボードURL」を送る。

去年は message.py（テキスト）と image-message.py（座標スクショ）に分かれ、
Google Drive 経由で画像を公開していた。今年は:
  1. 個人順位カード画像を生成（share_image）
  2. GitHub Pages に公開（Actions が docs/ を push してデプロイ）
  3. 公開URLが見えるようになってから、画像＋テキストを push
という流れにする。ローカル実行では公開URLが無いので送信はスキップする。

グループID宛の push なので、グループ全員に表示される。
"""
from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

import requests

from .config import ROOT, Settings, load_settings
from .share_image import image_filename
from .standings import Snapshot, load_latest

PUSH_ENDPOINT = "https://api.line.me/v2/bot/message/push"

# クソ雑魚（最下位）へのあおり文。{name}=名前 / {pt}=符号付きポイント（例 -204.9）
# 毎週この中からランダムで1つ、シーズン中は被らないように出す。
TAUNTS = [
    "🀄 今週のクソ雑魚は {name}（{pt}）。期待を裏切らないマイナスっぷり、お見事。",
    "🀄 速報：クソ雑魚{name} が沈んでいます（{pt}）。海底より深い。",
    "🀄 クソ雑魚{name}（{pt}）、君のためにこのリーグがある。みんなの心の支えだ。",
    "🀄 クソ雑魚{name}。{pt}って、わざとやってる？才能を感じる。",
    "🀄 クソ雑魚{name}（{pt}）。安定の底。地球の中心はここにあった。",
    "🀄 クソ雑魚はこの男！ {name}（{pt}）。マイナスの美学、極めし者。",
    "🀄 クソ雑魚{name}、{pt}。ありがとう。",
    "🀄 クソ雑魚{name}（{pt}）に拍手。誰かが最下位をやらねばならない、その尊い犠牲。",
    "🀄 クソ雑魚{name}（{pt}）。放銃センスだけは全国区。",
    "🀄 発掘調査の結果、最深部からクソ雑魚 {name}（{pt}）が発見されました。",
    "🀄 クソ雑魚{name}、{pt}。この人がいるだけでみんな安心できる。ありがとう。",
    "🀄 クソ雑魚認定書\n{name} くん（{pt}）\nあなたは今週、卓の最下位という重責を\n見事に全うされました。\nその献身を讃え、ここにクソ雑魚として認定します。",
    "🀄 クソ雑魚{name}（{pt}）。チームが悪いんじゃない、たぶん君だ。",
    "🀄 クソ雑魚{name}、{pt}。マイナスを彫り続ける職人。",
    "🀄 クソ雑魚の椅子、温めているのは {name}（{pt}）くん。座り心地はどう？",
    "🀄 クソ雑魚{name}（{pt}）。この点数を出すのって、すごいな。",
    "🀄 悲報：{name}がクソ雑魚ですwwwwww {pt}ってwwwwww",
    "🀄 クソ雑魚{name}（{pt}）笑",
    "🀄 本日の底辺代表 {name}（{pt}）。堂々のマイナス、風格すら漂う。",
    "🀄 クソ雑魚 {name}、{pt}。プラスってどんな味だったか覚えてる？",
    "🀄 クソ雑魚 {name}（{pt}）。もはやマイナスが定位置。おつかれさま。",
    "🀄 クソ雑魚 {name}（{pt}）。今日も麻雀の神に嫌われている。",
    "🀄 クソ雑魚 {name}、{pt}。その沈みっぷり、もう芸術の域。",
    "🀄 クソ雑魚 {name}（{pt}）。放銃で世界を救う！",
    "🀄 クソ雑魚 {name}、{pt}。この人のおかげでみんなが輝ける。",
    "🀄 クソ雑魚 {name}（{pt}）。ラス回避、という概念を知らない男。",
    "🀄 クソ雑魚 {name}（{pt}）。放銃と親被りとときどきピンヅモ。",
    "🀄 クソ雑魚 {name}、{pt}。トップの背中が地平線の彼方に消えていく。",
    "🀄 クソ雑魚 {name}（{pt}）。もうあきらめろ。",
    "🀄 クソ雑魚 {name}、{pt}。ここまで負けると逆に清々しい。天晴れ。",
    "🀄 クソ雑魚 {name}（{pt}）。支払いできますか～？",
    "🀄 クソ雑魚 {name}（{pt}）。チームのせいにするな。お前の実力だ。",
    "🀄 クソ雑魚 {name}、{pt}。マイナスの伸びしろだけは無限大。",
    "🀄 クソ雑魚 {name}（{pt}）。息してる？",
    "🀄 クソ雑魚 {name}、{pt}。底が抜けてる。地下何階まで行く気だ。",
]


# 既存35種の番号は変更しない（taunts_used.json との互換性）。
ZAKO_TAUNTS = [
    "🀄 今週の雑魚は {name}（{pt}）。最下位じゃないからって安心している場合ではありません。",
    "🀄 雑魚 {name}（{pt}）。クソ雑魚のおかげで今日も6位です。",
    "🀄 雑魚 {name}（{pt}）。6位をキープ。安定感だけは素晴らしい。",
    "🀄 雑魚 {name}（{pt}）。クソ雑魚まであと一歩。ラス回避はお早めに。",
    "🀄 雑魚 {name}（{pt}）。順位表の下から読むと優勝争い。",
    "🀄 雑魚 {name}（{pt}）。下に一人いる、それが今週の安心材料。",
    "🀄 雑魚 {name}（{pt}）。上位争いよりもラス回避が熱い。",
    "🀄 雑魚 {name}（{pt}）。浮上の気配は次週に持ち越しです。",
    "🀄 雑魚 {name}（{pt}）。クソ雑魚の席、予約はまだ早いですよ。",
    "🀄 雑魚 {name}（{pt}）。順位表の下段からお届けしております。",
    "🀄 雑魚 {name}（{pt}）。今週もギリギリ最下位回避。",
    "🀄 雑魚 {name}（{pt}）。首位より、まずは5位を目指しましょう。",
    "🀄 雑魚 {name}（{pt}）。ポイント争奪戦、下位部門で奮闘中。",
    "🀄 雑魚 {name}（{pt}）。ラス回避に全力を注ぐ一週間でした。",
    "🀄 雑魚 {name}（{pt}）。そろそろ逆転劇の予告編をお願いします。",
]
BOTH_TAUNTS = [
    "🀄 雑魚 {name}（{pt}）とクソ雑魚 {last_name}（{last_pt}）。下位争いだけは見応えがあります。",
    "🀄 雑魚 {name}（{pt}）、クソ雑魚 {last_name}（{last_pt}）。順位表の下段は今日も平常運転。",
    "🀄 雑魚 {name} とクソ雑魚 {last_name}。最下位争い、絶賛開催中。",
    "🀄 雑魚 {name}（{pt}）とクソ雑魚 {last_name}（{last_pt}）。二人揃って浮上待ち。",
    "🀄 雑魚 {name}、クソ雑魚 {last_name}。今週のラス回避ダービーはこちら。",
    "🀄 雑魚 {name}（{pt}）とクソ雑魚 {last_name}（{last_pt}）。下位部門の主役たち。",
    "🀄 雑魚 {name}、クソ雑魚 {last_name}。下から数えればワンツーフィニッシュ。",
    "🀄 雑魚 {name}（{pt}）、クソ雑魚 {last_name}（{last_pt}）。来週こそ順位表を駆け上がれ。",
    "🀄 雑魚 {name} とクソ雑魚 {last_name}。いつでも入れ替わり歓迎の下位席。",
    "🀄 雑魚 {name}（{pt}）、クソ雑魚 {last_name}（{last_pt}）。今週の下位コンビ。",
    "🀄 雑魚 {name} とクソ雑魚 {last_name}。上位の背中を追う旅はまだ続く。",
    "🀄 雑魚 {name}（{pt}）、クソ雑魚 {last_name}（{last_pt}）。反撃の狼煙はいつ上がる？",
    "🀄 雑魚 {name} とクソ雑魚 {last_name}。ラス回避レース、次戦もお楽しみに。",
    "🀄 雑魚 {name}（{pt}）とクソ雑魚 {last_name}（{last_pt}）。順位表の守り神たち。",
    "🀄 雑魚 {name} とクソ雑魚 {last_name}。下位席の争奪戦も佳境です。",
]
ALL_TAUNTS = TAUNTS + ZAKO_TAUNTS + BOTH_TAUNTS
TARGET_RANGES = {
    "kuso": range(len(TAUNTS)),
    "zako": range(len(TAUNTS), len(TAUNTS) + len(ZAKO_TAUNTS)),
    "both": range(len(TAUNTS) + len(ZAKO_TAUNTS), len(ALL_TAUNTS)),
}


def _next_path(season: str) -> Path:
    return ROOT / "data" / "seasons" / season / "taunt_next.json"


def _scheduled_override(season: str) -> str:
    """次回の定期配信だけ適用。手動送信では消費しない。"""
    import os

    p = _next_path(season)
    if os.getenv("GITHUB_EVENT_NAME") != "schedule" or not p.exists():
        return ""
    target = json.loads(p.read_text(encoding="utf-8"))["target"]
    if target not in TARGET_RANGES:
        raise ValueError(f"不正な次回あおり対象: {target}")
    return target



def _used_path(season: str) -> Path:
    return ROOT / "data" / "seasons" / season / "taunts_used.json"


def _load_used(season: str) -> list[int]:
    f = _used_path(season)
    if not f.exists():
        return []
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return []


def choose_taunt(season: str, members, target: str = "") -> tuple[int, str]:
    """対象を70/20/10で抽選し、対象別の未使用文から選ぶ。"""
    if not members:
        return -1, "🀄 Mリーグ ポイント争奪戦"
    target = target or random.choices(["kuso", "zako", "both"], weights=[70, 20, 10], k=1)[0]
    if target not in TARGET_RANGES:
        raise ValueError(f"不正なあおり対象: {target}")
    if len(members) < 2:
        if target != "kuso":
            raise ValueError("下位2名の順位データが不足しています")
    group = TARGET_RANGES[target]
    used = set(_load_used(season))
    available = [i for i in group if i not in used] or list(group)
    idx = random.choice(available)
    last = members[-1]
    subject = last if target == "kuso" else members[-2]
    return idx, ALL_TAUNTS[idx].format(
        name=subject.name, pt=f"{subject.point:+.1f}",
        last_name=last.name, last_pt=f"{last.point:+.1f}",
    )


def persist_taunt(season: str, idx: int) -> None:
    """送信成功後、対象別に使用履歴を更新する。他の対象の履歴は維持する。"""
    group = next(g for g in TARGET_RANGES.values() if idx in g)
    used = _load_used(season)
    if all(i in used for i in group):
        used = [i for i in used if i not in group]
    if idx not in used:
        used.append(idx)
    p = _used_path(season)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(used, ensure_ascii=False), encoding="utf-8")


def _image_url(settings: Settings, snap: Snapshot) -> str:
    base = settings.dashboard_url.rstrip("/")
    return f"{base}/line/{image_filename(snap)}"


def _wait_until_public(url: str, timeout: int = 240, interval: int = 10) -> bool:
    """GitHub Pages のデプロイ反映を待つ（画像URLが200を返すまで）。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.head(url, timeout=15, allow_redirects=True)
            if r.status_code == 200:
                return True
        except requests.RequestException:
            pass
        time.sleep(interval)
    return False


def _jp_date(iso: str) -> str:
    """"2026-09-18" -> "9/18"（ISO表記のままだと日付が自動リンク化されるため）。"""
    try:
        _y, m, d = iso.split("-")
        return f"{int(m)}/{int(d)}"
    except ValueError:
        return iso


def build_messages(settings: Settings, snap: Snapshot, taunt_text: str) -> list[dict]:
    """画像＋あおり一言＋Dashboardボタン。順位詳細は画像で分かるので載せない。"""
    import os

    img = _image_url(settings, snap)
    body_contents = []
    # テスト送信などの先頭ラベル
    prefix = os.getenv("LINE_MESSAGE_PREFIX", "").strip()
    if prefix:
        body_contents.append({"type": "text", "text": prefix, "weight": "bold",
                              "size": "sm", "color": "#C62828", "wrap": True})
    body_contents.append({"type": "text", "text": taunt_text, "size": "md",
                          "weight": "bold", "color": "#111111", "wrap": True})

    bubble = {
        "type": "bubble",
        "body": {"type": "box", "layout": "vertical", "spacing": "sm",
                 "contents": body_contents},
        "footer": {"type": "box", "layout": "vertical", "contents": [{
            "type": "button", "style": "primary", "color": "#1B1B2F", "height": "sm",
            "action": {"type": "uri", "label": "Dashboard",
                       "uri": settings.dashboard_url},
        }]},
    }
    alt = taunt_text.replace("\n", " ")[:60]
    flex = {"type": "flex", "altText": alt, "contents": bubble}

    return [
        {"type": "image", "originalContentUrl": img, "previewImageUrl": img},
        flex,
    ]


def send(settings: Settings, snap: Snapshot, wait_public: bool = True) -> None:
    if not settings.dashboard_url:
        raise RuntimeError(
            "DASHBOARD_URL が未設定です。画像の公開URLを作れないため送信できません。"
        )
    img = _image_url(settings, snap)
    if wait_public:
        print(f"画像の公開待ち: {img}")
        if not _wait_until_public(img):
            raise RuntimeError(f"画像URLが公開されませんでした: {img}")

    import os
    custom = os.getenv("LINE_TAUNT_TEXT", "").strip()
    scheduled_target = _scheduled_override(snap.season) if not custom else ""
    manual_target = os.getenv("LINE_TAUNT_TARGET", "").strip()
    if custom:
        idx, taunt_text = -1, custom
    else:
        idx, taunt_text = choose_taunt(snap.season, snap.members, scheduled_target or manual_target)
        if scheduled_target and idx < 0:
            raise RuntimeError("次回指定に必要な順位データがありません")

    headers = {
        "Authorization": f"Bearer {settings.line_channel_access_token}",
        "Content-Type": "application/json",
    }
    payload = {"to": settings.line_target_id,
               "messages": build_messages(settings, snap, taunt_text)}
    resp = requests.post(PUSH_ENDPOINT, headers=headers, json=payload, timeout=30)
    if resp.status_code != 200:
        raise RuntimeError(f"LINE送信エラー: {resp.status_code} {resp.text}")
    if idx >= 0:
        persist_taunt(snap.season, idx)  # 送信成功後に使用済み確定
    if scheduled_target:
        _next_path(snap.season).unlink()
    print(f"✅ LINE送信完了（あおり文 #{idx + 1}）")


def main(argv: list[str] | None = None) -> int:
    """公開済みの画像を参照して LINE 送信する（Actions のデプロイ後ステップ用）。

    --no-wait で公開待ちをスキップ（既に公開済みの場合）。
    """
    import argparse

    parser = argparse.ArgumentParser(description="LINEに個人順位スクショ＋URLを送信")
    parser.add_argument("--no-wait", action="store_true", help="画像の公開待ちをしない")
    args = parser.parse_args(argv)

    settings = load_settings(require_line=True)
    snap = load_latest()
    if snap is None:
        print("latest.json がありません。先に集計を実行してください。")
        return 1
    send(settings, snap, wait_public=not args.no_wait)
    return 0


if __name__ == "__main__":
    sys.exit(main())
