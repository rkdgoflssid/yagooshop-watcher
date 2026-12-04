# 야중사 스타디움샵 24시간 신상품 감시기 (`yagooshop-watcher`)

`https://www.yagooshop.com/goods/goods_list.php?cateCd=028` (회원전용 카테고리)에 새 상품이 올라오면 **핸드폰(`ntfy` 푸시)** 및 **맥(데스크톱 알림·브라우저 자동 열기)**으로 즉시 알려줍니다.

---

## 1. 맥이 꺼져 있어도 24시간 알림 받기 (GitHub Actions 무료 설정)

> **Public(공개) 저장소**로 만들면 GitHub Actions 실행 시간이 **완전 무료·무제한**입니다.  
> 개인 `ntfy` 토픽 이름은 코드에 포함되지 않고 GitHub 암호화 시크릿(`NTFY_TOPIC`)에만 안전하게 저장됩니다.

### 1단계: GitHub에서 새 저장소 만들기
1. [https://github.com/new](https://github.com/new) 접속
2. Repository name에 `yagooshop-watcher` 입력
3. **Public** 선택 (무제한 무료 실행용) 후 **Create repository** 클릭 *(README 추가 체크 해제)*

### 2단계: 내 맥에서 GitHub로 코드 올리기
터미널에서 아래 두 줄만 실행합니다 (`<본인아이디>` 부분만 본인 GitHub 아이디로 변경):

```bash
cd /Users/josungmo/.gemini/antigravity/scratch/yagooshop-watcher
git remote add origin https://github.com/<본인아이디>/yagooshop-watcher.git
git push -u origin main
```

### 3단계: `ntfy` 토픽 시크릿 등록 및 첫 실행 확인
1. GitHub 저장소 상단 **Settings** → 왼쪽 메뉴 **Secrets and variables** → **Actions** 클릭
2. **New repository secret** 클릭:
   - **Name**: `NTFY_TOPIC`
   - **Secret**: `yagoo` *(또는 ntfy 앱에서 구독한 본인만의 비밀 토픽 이름)*
3. 상단 **Actions** 탭 클릭 → 왼쪽 **Yagooshop New Goods Watcher** 선택 → **Run workflow** 클릭
   - `핸드폰으로 연동 테스트 푸시 알림 보내기`를 체크하고 실행하면 폰으로 즉시 테스트 알림이 도착합니다!

---

## 2. 맥에서 직접 실행하기 (로컬 1분 감시)

```bash
python3 /Users/josungmo/.gemini/antigravity/scratch/yagooshop-watcher/watcher.py --interval 60
```
