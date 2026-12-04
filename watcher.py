#!/usr/bin/env python3
"""
Yagooshop (야중사 스타디움샵) 신상품 감시 스크립트
대상 URL: https://www.yagooshop.com/goods/goods_list.php?cateCd=028
"""

import argparse
import datetime as dt
import html
import json
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_STATE_FILE = BASE_DIR / "state.json"
DEFAULT_LOG_FILE = BASE_DIR / "watcher.log"
LOCAL_CONFIG_FILE = BASE_DIR / "config.local.json"

BASE_SITE = "https://www.yagooshop.com"
DEFAULT_CATE_CD = "028"
NTFY_ENDPOINT = "https://ntfy.sh"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def load_default_ntfy_topic() -> str:
    env_val = os.environ.get("NTFY_TOPIC", "").strip()
    if env_val:
        return env_val
    if LOCAL_CONFIG_FILE.exists():
        try:
            cfg = json.loads(LOCAL_CONFIG_FILE.read_text(encoding="utf-8"))
            return str(cfg.get("ntfy_topic", "")).strip()
        except Exception:
            pass
    return ""


DEFAULT_NTFY_TOPIC = load_default_ntfy_topic()


def now_str() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log(msg: str, log_file: Path = DEFAULT_LOG_FILE) -> None:
    line = f"[{now_str()}] {msg}"
    print(line, flush=True)
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def fetch_html(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
    )
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read()
    for enc in ("utf-8", "euc-kr", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_goods_from_page(page_html: str) -> Tuple[List[Dict[str, str]], List[int]]:
    gl_start = page_html.find('<div class="goods_list_cont">')
    if gl_start == -1:
        raise ValueError("상품 목록 영역(goods_list_cont)을 찾을 수 없습니다.")

    pag_start = page_html.find('<div class="pagination">', gl_start)
    list_region = page_html[gl_start:pag_start] if pag_start != -1 else page_html[gl_start:]

    items: List[Dict[str, str]] = []
    boxes = list_region.split('<div class="item_box')[1:]
    for box in boxes:
        gno_m = re.search(r"goods_view\.php\?goodsNo=(\d+)", box)
        if not gno_m:
            continue
        goods_no = gno_m.group(1)

        name_m = re.search(r'<strong class="item_name">(.*?)</strong>', box, re.S)
        if name_m:
            name = html.unescape(re.sub(r"<[^>]+>", "", name_m.group(1)).strip())
        else:
            nm_attr = re.search(r'data-goods-nm="([^"]*)"', box)
            name = html.unescape(nm_attr.group(1).strip()) if nm_attr else f"상품 {goods_no}"

        brand_m = re.search(r'<span class="item_brand">\s*<strong>(.*?)</strong>', box, re.S)
        brand = html.unescape(re.sub(r"<[^>]+>", "", brand_m.group(1)).strip()) if brand_m else ""

        price_m = re.findall(
            r'<strong class="item_price">\s*<span[^>]*>\s*<em>(.*?)</em>', box, re.S
        )
        if price_m:
            price = f"{price_m[0].strip()}원"
        elif "품절" in box or "soldout" in box.lower():
            price = "품절"
        else:
            p_attr = re.search(r'data-goods-price="([^"]*)"', box)
            if p_attr:
                try:
                    price = f"{int(float(p_attr.group(1))):,}원"
                except ValueError:
                    price = p_attr.group(1)
            else:
                price = "가격 확인 필요"

        url = f"{BASE_SITE}/goods/goods_view.php?goodsNo={goods_no}"
        items.append(
            {
                "goods_no": goods_no,
                "name": name,
                "brand": brand,
                "price": price,
                "url": url,
            }
        )

    other_pages: List[int] = []
    if pag_start != -1:
        pag_end = page_html.find("<!-- //goods_list_item -->", pag_start)
        pag_region = page_html[pag_start : pag_end if pag_end != -1 else pag_start + 2000]
        for p_str in re.findall(r"goods_list\.php\?[^\"']*page=(\d+)", pag_region):
            p_num = int(p_str)
            if p_num > 1 and p_num not in other_pages:
                other_pages.append(p_num)

    return items, other_pages


def fetch_all_category_goods(cate_cd: str = DEFAULT_CATE_CD) -> List[Dict[str, str]]:
    first_url = f"{BASE_SITE}/goods/goods_list.php?cateCd={cate_cd}&pageNum=40&page=1"
    first_html = fetch_html(first_url)
    all_items, other_pages = parse_goods_from_page(first_html)

    seen_ids = {item["goods_no"] for item in all_items}
    visited_pages = {1}
    queue = list(other_pages)

    while queue and len(visited_pages) < 10:
        page = queue.pop(0)
        if page in visited_pages:
            continue
        visited_pages.add(page)
        page_url = f"{BASE_SITE}/goods/goods_list.php?cateCd={cate_cd}&pageNum=40&page={page}"
        page_html = fetch_html(page_url)
        items, more_pages = parse_goods_from_page(page_html)
        for item in items:
            if item["goods_no"] not in seen_ids:
                seen_ids.add(item["goods_no"])
                all_items.append(item)
        for mp in more_pages:
            if mp not in visited_pages and mp not in queue:
                queue.append(mp)

    return all_items


def send_macos_notification(title: str, subtitle: str, message: str, sound: str = "Glass") -> None:
    applescript = (
        "on run argv\n"
        "  set notifTitle to item 1 of argv\n"
        "  set notifSubtitle to item 2 of argv\n"
        "  set notifBody to item 3 of argv\n"
        "  set notifSound to item 4 of argv\n"
        "  display notification notifBody with title notifTitle subtitle notifSubtitle sound name notifSound\n"
        "end run"
    )
    subprocess.run(
        ["/usr/bin/osascript", "-e", applescript, title, subtitle, message, sound],
        check=False,
    )


def send_ntfy_notification(
    topic: str,
    title: str,
    message: str,
    click_url: str,
    log_file: Path = DEFAULT_LOG_FILE,
    priority: int = 4,
) -> bool:
    if not topic:
        return False
    payload = {
        "topic": topic,
        "title": title,
        "message": message,
        "priority": priority,
        "tags": ["baseball", "bell"],
        "click": click_url,
        "actions": [
            {
                "action": "view",
                "label": "상품 바로가기",
                "url": click_url,
            }
        ],
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        NTFY_ENDPOINT,
        data=data,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    try:
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            resp.read()
        log(f"ntfy 모바일 푸시 발송 완료 (topic={topic})", log_file)
        return True
    except Exception as exc:
        log(f"ntfy 모바일 푸시 발송 실패 (topic={topic}): {exc}", log_file)
        return False


def open_in_browser(urls: List[str], fallback_url: str, max_tabs: int = 5) -> None:
    targets = urls if len(urls) <= max_tabs else [fallback_url]
    for u in targets:
        subprocess.run(["/usr/bin/open", u], check=False)


def load_state(state_file: Path) -> Optional[Dict]:
    if not state_file.exists():
        return None
    try:
        with open(state_file, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save_state(state_file: Path, state: Dict) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = state_file.with_suffix(".tmp")
    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    tmp_file.replace(state_file)


def notify_new_items(
    new_items: List[Dict[str, str]],
    cate_cd: str,
    open_browser: bool = True,
    ntfy_topic: str = DEFAULT_NTFY_TOPIC,
    log_file: Path = DEFAULT_LOG_FILE,
    use_macos_notify: bool = True,
) -> None:
    category_url = f"{BASE_SITE}/goods/goods_list.php?cateCd={cate_cd}"
    if use_macos_notify and sys.platform == "darwin":
        if len(new_items) == 1:
            item = new_items[0]
            title = "야중사 신상품 등록 알림"
            subtitle = item["price"]
            body = f"{item['brand'] + ' ' if item.get('brand') else ''}{item['name']}"
            send_macos_notification(title, subtitle, body)
        else:
            first = new_items[0]
            title = f"야중사 신상품 {len(new_items)}건 등록!"
            subtitle = f"외 {len(new_items) - 1}건 추가됨"
            body = f"{first['name']} ({first['price']})"
            send_macos_notification(title, subtitle, body)

    if ntfy_topic:
        if len(new_items) <= 5:
            for item in new_items:
                label_name = f"{item['brand'] + ' ' if item.get('brand') else ''}{item['name']}"
                send_ntfy_notification(
                    topic=ntfy_topic,
                    title="야중사 신상품 등록 알림",
                    message=f"{label_name}\n가격: {item['price']}",
                    click_url=item["url"],
                    log_file=log_file,
                )
        else:
            lines = [f"- {it['name']} ({it['price']})" for it in new_items[:5]]
            lines.append(f"외 {len(new_items) - 5}건 더보기")
            send_ntfy_notification(
                topic=ntfy_topic,
                title=f"야중사 신상품 {len(new_items)}건 등록!",
                message="\n".join(lines),
                click_url=category_url,
                log_file=log_file,
            )

    if open_browser and sys.platform == "darwin":
        open_in_browser([it["url"] for it in new_items], fallback_url=category_url)


def check_once(
    cate_cd: str,
    state_file: Path,
    log_file: Path,
    init_only: bool = False,
    open_browser: bool = True,
    ntfy_topic: str = DEFAULT_NTFY_TOPIC,
    cloud_mode: bool = False,
) -> List[Dict[str, str]]:
    items = fetch_all_category_goods(cate_cd)
    state = load_state(state_file)
    timestamp = now_str()

    if state is None or "known_goods" not in state or init_only:
        known = {}
        for it in items:
            known[it["goods_no"]] = {
                **it,
                "first_seen": timestamp,
                "last_seen": timestamp,
            }
        save_state(
            state_file,
            {
                "cate_cd": cate_cd,
                "updated_at": timestamp,
                "current_count": len(items),
                "known_goods": known,
            },
        )
        log(f"초기 상품 목록 저장 완료: 총 {len(items)}개 (cateCd={cate_cd})", log_file)
        return []

    known: Dict[str, Dict] = state["known_goods"]
    new_items: List[Dict[str, str]] = []

    for it in items:
        gno = it["goods_no"]
        if gno not in known:
            new_items.append({**it, "reason": "신규 상품 등록"})
            known[gno] = {
                **it,
                "first_seen": timestamp,
                "last_seen": timestamp,
            }
        else:
            prev_name = known[gno].get("name", "")
            if prev_name and prev_name != it["name"]:
                new_items.append({**it, "reason": f"상품명 변경 ({prev_name} -> {it['name']})"})
            known[gno].update(it)
            known[gno]["last_seen"] = timestamp

    if not cloud_mode or new_items:
        state["updated_at"] = timestamp
        state["current_count"] = len(items)
        state["known_goods"] = known
        save_state(state_file, state)

    if new_items:
        log(f"신상품 {len(new_items)}건 감지!", log_file)
        for it in new_items:
            log(f"  -> [{it['goods_no']}] {it['name']} ({it['price']}) {it['url']}", log_file)
        notify_new_items(
            new_items,
            cate_cd=cate_cd,
            open_browser=open_browser and not cloud_mode,
            ntfy_topic=ntfy_topic,
            log_file=log_file,
            use_macos_notify=not cloud_mode,
        )
    else:
        log(f"변동 없음 (현재 상품 {len(items)}개 확인)", log_file)

    return new_items


def main() -> int:
    parser = argparse.ArgumentParser(description="야중사 스타디움샵 신상품 감시 스크립트")
    parser.add_argument("--cate-cd", default=DEFAULT_CATE_CD, help="감시할 카테고리 코드 (기본: 028)")
    parser.add_argument("--interval", type=int, default=60, help="확인 주기(초, 기본: 60)")
    parser.add_argument("--checks", type=int, default=0, help="지정 횟수만큼만 반복 확인 후 종료 (0=무한 반복)")
    parser.add_argument("--ntfy-topic", default=DEFAULT_NTFY_TOPIC, help="ntfy 토픽 이름 (환경변수 NTFY_TOPIC 지원)")
    parser.add_argument("--state-file", type=Path, default=DEFAULT_STATE_FILE, help="상태 저장 JSON 경로")
    parser.add_argument("--log-file", type=Path, default=DEFAULT_LOG_FILE, help="로그 파일 경로")
    parser.add_argument("--init", action="store_true", help="현재 상품 목록으로 상태만 초기화하고 종료")
    parser.add_argument("--once", action="store_true", help="1회만 확인하고 종료")
    parser.add_argument("--cloud", action="store_true", help="클라우드(GitHub Actions) 전용 모드")
    parser.add_argument(
        "--exit-on-new",
        action="store_true",
        help="신상품 감지 시 알림 발송 후 즉시 종료 (Antigravity 채팅 알림 연동용)",
    )
    parser.add_argument("--no-browser", action="store_true", help="브라우저 자동 열기 비활성화")
    parser.add_argument("--test-notify", action="store_true", help="테스트 알림 1회 발송 후 종료")
    args = parser.parse_args()

    if args.test_notify:
        category_url = f"{BASE_SITE}/goods/goods_list.php?cateCd={args.cate_cd}"
        if not args.cloud and sys.platform == "darwin":
            send_macos_notification(
                "야중사 모바일 알림 연동 완료",
                f"ntfy 토픽: {args.ntfy_topic}",
                "이제 신상품 등록 시 핸드폰으로도 즉시 푸시 알림이 발송됩니다.",
            )
        if args.ntfy_topic:
            send_ntfy_notification(
                topic=args.ntfy_topic,
                title="야중사 신상품 감시 연동 완료",
                message="새 상품이 올라오면 이 알림으로 즉시 알려드립니다. 알림을 누르면 상품 페이지가 열립니다!",
                click_url=category_url,
                log_file=args.log_file,
            )
        log("테스트 알림 발송 완료", args.log_file)
        return 0

    if args.init:
        check_once(
            cate_cd=args.cate_cd,
            state_file=args.state_file,
            log_file=args.log_file,
            init_only=True,
            open_browser=not args.no_browser,
            ntfy_topic=args.ntfy_topic,
            cloud_mode=args.cloud,
        )
        return 0

    if args.once:
        new_items = check_once(
            cate_cd=args.cate_cd,
            state_file=args.state_file,
            log_file=args.log_file,
            init_only=False,
            open_browser=not args.no_browser,
            ntfy_topic=args.ntfy_topic,
            cloud_mode=args.cloud,
        )
        if new_items:
            print("NEW_ITEMS_JSON:" + json.dumps(new_items, ensure_ascii=False), flush=True)
        return 0

    log(
        f"감시 시작: cateCd={args.cate_cd}, 주기={args.interval}초, "
        f"checks={args.checks or 'inf'}, cloud={args.cloud}, ntfy={'on' if args.ntfy_topic else 'off'}",
        args.log_file,
    )
    first_check = True
    done_checks = 0
    while True:
        try:
            new_items = check_once(
                cate_cd=args.cate_cd,
                state_file=args.state_file,
                log_file=args.log_file,
                init_only=False,
                open_browser=not args.no_browser,
                ntfy_topic=args.ntfy_topic,
                cloud_mode=args.cloud,
            )
            first_check = False
            done_checks += 1
            if new_items and args.exit_on_new:
                print("NEW_ITEMS_JSON:" + json.dumps(new_items, ensure_ascii=False), flush=True)
                return 0
            if args.checks > 0 and done_checks >= args.checks:
                return 0
        except KeyboardInterrupt:
            log("사용자 요청으로 감시 종료", args.log_file)
            return 0
        except Exception as exc:
            done_checks += 1
            if first_check and not args.cloud:
                log(f"초기 연결 실패로 종료: {exc}", args.log_file)
                return 1
            log(f"확인 중 오류 발생 (다음 주기에 재시도): {exc}", args.log_file)
            if args.checks > 0 and done_checks >= args.checks:
                return 1

        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
