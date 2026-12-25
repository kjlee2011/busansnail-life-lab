# 🐌 부산달팽이 생활연구소

살림에 진짜 쓸모 있는 것만 골라 드리는 **정적 블로그**예요. 투자 블로그 「부산달팽이 경제연구소」와는 완전히 분리된 생활 꿀템(생활가전·살림꿀템·IT·디지털·주방·식품) 블로그입니다.

- **호스팅**: Cloudflare Workers 정적 자산 무료 (`*.workers.dev`, `wrangler.jsonc`) — 이 GitHub 저장소와 연결하면 `main` 브랜치에 push 할 때마다 자동 배포돼요.
- **빌드**: Python 3 표준 라이브러리만 사용 (`build.py`) — 추가 설치·패키지 없음, 빌드 실패 0%.
- **쿠팡 파트너스 ID**: `AF4300699` (공개 가능한 식별자, 비밀키 아님)

> ⚠️ **비밀값(API 키·토큰·비밀번호)은 이 저장소에 절대 넣지 않습니다.** `config.json`에는 공개돼도 되는 사이트 설정과 파트너스 ID만 들어 있어요.

---

## 1. 폴더 구조

```
busansnail-life-lab/
├─ config.json              # 사이트명·부제·쿠팡 파트너스 ID·대가성 문구·카테고리
├─ build.py                 # posts/*.md → public/ 정적 HTML 빌더 (표준 라이브러리만)
├─ posts/
│  └─ 2026-12-24-welcome.md # 샘플 글 1건 (오픈 안내, sponsored: false)
├─ templates/
│  └─ post_template.md      # 제휴 글 표준 템플릿 (복사해서 사용)
├─ static/
│  └─ style.css             # 스타일 원본 (빌드 시 public/style.css 로 복사)
├─ public/                  # 빌드 결과물 (커밋됨 · Cloudflare Workers 정적 자산 폴더)
│  ├─ index.html            # 글 목록 + 카테고리 필터
│  ├─ posts/<slug>/index.html
│  ├─ style.css
│  ├─ 404.html
│  ├─ robots.txt
│  ├─ sitemap.xml
│  └─ .nojekyll
├─ .gitignore
└─ README.md
```

---

## 2. 새 글 추가 · 자동 발행 방법

### 제휴 글 (쿠팡 파트너스)

1. `templates/post_template.md` 를 복사해 `posts/YYYY-MM-DD-영문슬러그.md` 로 저장
2. 앞부분(frontmatter)과 본문을 채웁니다.
   - `sponsored: true` → 제목 앞 `[광고]` 자동 보장 + **본문 첫 줄**에 공정위 대가성 문구 자동 삽입
   - `ai_character: true` → `[가상인물 포함]` 배지 자동 표시
   - 쿠팡 링크는 본문에 **한 줄 전체가 링크**인 줄로 넣으면 CTA 버튼으로 바뀝니다:
     ```markdown
     [👉 쿠팡에서 오늘 가격 확인하기](https://link.coupang.com/a/실제링크)
     ```
3. 빌드 → 검증 → 푸시:
   ```bash
   python3 build.py --check
   git add -A && git commit -m "글: 제품명 비교" && git push origin main
   ```
   → Cloudflare Pages가 자동으로 다시 배포합니다 (보통 수십 초).

### 일반 글 (광고 아님)

`posts/2026-12-24-welcome.md` 처럼 `sponsored: false`, `ai_character: false` 로 작성하면 됩니다. 링크가 외부로 나가면 `rel="noopener"` 만 붙고, `sponsored` 는 붙지 않아요.

### frontmatter 항목

| 키 | 필수 | 설명 |
| --- | --- | --- |
| `title` | ✅ | 글 제목. `sponsored: true` 면 `[광고]` 가 없을 때 자동으로 앞에 붙음 |
| `date` | ✅ | `YYYY-MM-DD` (목록 정렬 기준) |
| `category` | ✅ | `config.json` 의 `categories` 중 하나: `생활가전`, `살림꿀템`, `IT·디지털`, `주방·식품`, `안내` |
| `sponsored` | | `true` = 제휴(광고) 글. `[광고]`·대가성 문구·링크 `rel="sponsored nofollow noopener noreferrer"` 자동 |
| `ai_character` | | `true` = `[가상인물 포함]` 배지 표시 |
| `summary` | | 목록 카드·검색 설명에 쓰이는 한두 문장 |
| `tags` | | `["쿠팡", "가성비"]` 형태 |
| `slug` | | (선택) URL 주소. 없으면 파일명(확장자 제외) 사용 |
| `draft` | | `true` 면 빌드에서 제외 |

### 본문에서 쓸 수 있는 마크다운

제목(`##`, `###`), 문단, **굵게**, `- 목록`, `1. 번호목록`, 체크박스(`- [ ]`, `- [x]`), 표(`| a | b |`), 인용(`>`), 코드(`` ` ``, ``` ```), 구분선(`---`), 이미지(`![설명](주소)`), 링크(`[글자](주소)`), 한 줄 링크 → CTA 버튼. 원시 HTML은 글자 그대로 표시됩니다. `{{PARTNER_ID}}` 는 `AF4300699` 로 치환돼요.

### 로컬 미리보기

```bash
python3 build.py          # public/ 재생성
python3 -m http.server 8000 -d public
# 브라우저에서 http://localhost:8000
```

---

## 3. 자동으로 지켜 주는 규정 (표시광고법·공정위 대가성 고지)

`sponsored: true` 인 글은 빌드가 아래를 **자동으로 보장**하고, `python3 build.py --check` 가 하나라도 빠지면 실패합니다.

| 항목 | 자동 동작 |
| --- | --- |
| 제목 앞 `[광고]` | 없으면 제목 맨 앞에 자동으로 붙임 (제목 뱃지 스타일로 표시) |
| 공정위 대가성 문구 | `이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.` 를 **본문 최상단 첫 요소**로 자동 삽입. 작성자가 본문에 직접 적었어도 중복되지 않게 정리하고 항상 맨 앞에 배치 |
| 제휴 링크 속성 | 모든 외부 링크·CTA 버튼에 `target="_blank" rel="sponsored nofollow noopener noreferrer"` |
| 가상인물 표시 | `ai_character: true` → 목록 카드와 상세 글에 `[가상인물 포함]` 배지 |
| 글 하단 안내 | 대가성 고지 + 가격·재고 변동 안내 + 제품 정보 확인 안내 (`config.json` 의 `article_footer_notes`) |
| 사이트 하단 | 쿠팡 파트너스 활동 고지 문구 상시 표시 |

### 공정위 규정 체크리스트 (글 쓸 때)

- [ ] `sponsored: true` 로 설정했나요? (제목 `[광고]`·본문 첫 줄 문구가 자동으로 붙습니다)
- [ ] 실제로 써보지 않은 제품을 "써봤다"고 쓰지 않았나요?
- [ ] 가격·스펙은 판매처 표기 기준이며 바뀔 수 있다고 안내했나요?
- [ ] 단점·아쉬운 점도 적었나요?
- [ ] AI 캐릭터가 쓴 글이면 `ai_character: true` 로 `[가상인물 포함]` 을 표시했나요?
- [ ] 쿠팡 링크는 쿠팡 파트너스에서 발급받은 본인 링크인가요?
- [ ] `python3 build.py --check` 가 통과했나요?

---

## 4. Cloudflare Pages 연결 (3단계)

GitHub 저장소(`kjlee2011/busansnail-life-lab`)가 이미 만들어져 있으니, Cloudflare 대시보드에서 아래만 하면 됩니다.

1. **Workers & Pages → Create → Pages → Connect to Git** 에서 GitHub 계정 `kjlee2011` 연결 → 저장소 `busansnail-life-lab` 선택
2. 빌드 설정 입력:
   - **Production branch**: `main`
   - **Framework preset**: `None`
   - **Build command**: *(비워 두세요 — 빈칸)*
   - **Build output directory**: `public`
3. **Save and Deploy** → `https://busansnail-life-lab.bigbro2.workers.dev` 로 열림

> 빌드 명령이 없어서 Cloudflare 서버가 Python을 돌리지 않고, 미리 빌드해서 커밋된 `public/` 을 그대로 배포합니다(빌드 실패 0%). 글을 고치면 로컬에서 `python3 build.py` → `git push` 만 하면 자동 재배포돼요.
>
> 나중에 직접 도메인을 붙이면 `config.json` 의 `base_url` 을 새 주소로 바꾸고 `python3 build.py` 후 push 하세요 (sitemap·canonical 주소가 바뀝니다).

---

## 5. 설정 바꾸기 (`config.json`)

| 키 | 현재 값 | 의미 |
| --- | --- | --- |
| `site_name` | 부산달팽이 생활연구소 | 사이트 이름 |
| `tagline` | 살림에 진짜 쓸모 있는 것만 골라 드려요 | 헤더 부제 |
| `base_url` | https://busansnail-life-lab.bigbro2.workers.dev | canonical·sitemap 기준 주소 |
| `coupang_partner_id` | AF4300699 | 쿠팡 파트너스 ID (공개 식별자) |
| `disclosure_text` | 이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다. | 자동 삽입 대가성 문구 |
| `categories` | 생활가전, 살림꿀템, IT·디지털, 주방·식품, 안내 | 카테고리 탭 순서 |
| `article_footer_notes` | 가격·재고 변동 / 제품 정보 안내 | 모든 글 하단 안내문 |
