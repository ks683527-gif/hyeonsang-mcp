# 현상분석 MCP

프로젝트 서울(project.seoul.go.kr) 설계공모 결과 페이지의 URL만 주면, AI가 당선작을 수집하고 분석해서
**요약 PPT(개요 1장 + 작품별 1장 + 비교·채점 1장), PDF, 이미지 클릭 확대 HTML 뷰어**를 만들어 주는 도구입니다.
Claude, ChatGPT(데스크톱·Codex), Gemini(CLI) 어디서든 같은 서버를 씁니다.

## 빠른 시작

Python 3.10 이상이 필요합니다. (Windows는 설치 화면에서 "Add python.exe to PATH" 체크)

```
git clone https://github.com/HUEY1924/hyeonsang-mcp.git
cd hyeonsang-mcp
python install.py --pip          # 라이브러리 설치
python server.py --selftest      # 모두 [OK] 가 나와야 정상
claude mcp add --scope user hyeonsang -- python "<이 폴더의 전체 경로>/server.py"   # Claude Code 에 등록
```

앱을 재시작한 뒤 대화창에 이렇게 말하면 끝입니다.

> 이 공모 당선작을 현상분석 해줘: https://project.seoul.go.kr/view/viewDetailCptt.do?cpttMstSeq=718

Claude Desktop · Codex · Gemini CLI 등록 방법과 결과 폴더 설정은 아래 [설치](#설치)를 보세요.
사이트 이용 책임과 수집물 재배포 금지 등은 맨 아래 [고지 · 면책](#고지--면책)을 꼭 읽어 주세요.

## 만들어지는 것

```
<결과 폴더>\<공모명>_현상분석\
  00_공모자료\         공고문, 설계공모지침서, 서식, 대상지 이미지 (8MB 넘는 파일은 주소만 받지않은_큰자료.txt 에 기록)
  1_당선작_#16_...\    이미지 + 설계내용.md (작품설명·심사평)
  2_2등작_... ~ 5_...
  <공모명>_현상분석.pptx / .pdf / .html
  <공모명>_현상분석_iPad.html   (아이패드·구글드라이브용: 이미지가 HTML 안에 들어 있어 파일 하나만 열어도 보임)
  _작업데이터\          data.json, analysis.json, 보고서용 축소 이미지
```

용량 정책(한 공모 약 26MB, 목표 30MB 이하): 모든 이미지를 JPEG 로 줄여 저장합니다. 도면(배치도·평면도·입면도·단면도)은 긴 변 1800px, 설계도판은 1400px, 조감도·투시도·개념도 등은 900px. 원본이 필요하면 공모 페이지에서 직접 받으세요.

## 준비물

- Python 3.10 이상 (python.org 에서 설치, 설치 화면에서 "Add python.exe to PATH" 체크)
- 인터넷 연결
- PowerPoint(선택): 있으면 PDF를 PowerPoint로 변환해 가장 깔끔합니다. 없으면 자체 렌더링 PDF가 만들어집니다.

## 설치

1. 이 폴더(`hyeonsang-mcp`)를 원하는 곳에 둡니다. 예: `<설치폴더>\hyeonsang-mcp`
2. 명령 프롬프트(또는 PowerShell)를 열고 이 폴더로 이동한 뒤 라이브러리를 설치합니다.
   ```
   cd /d "<설치폴더>\hyeonsang-mcp"
   python install.py --pip
   ```
3. 점검합니다. 모두 `[OK]` 면 정상입니다.
   ```
   python server.py --selftest
   ```
4. 사용하는 앱에 등록합니다(아래). 설정 내용만 미리 보려면 `python install.py`.

결과 폴더 기본 위치는 `G:\내 드라이브\현상설계 분석`(구글 드라이브가 있을 때) 또는 `사용자 홈 폴더\현상설계 분석` 입니다. 바꾸려면 환경변수 `HYEONSANG_OUTPUT_DIR` 를 지정하세요(`install.py` 가 설정에 넣어 줍니다). 

### Claude Desktop

```
python install.py --apply claude-desktop
```
Claude Desktop 을 **완전히 종료(트레이 아이콘 포함)했다가 다시 실행**합니다. 입력창의 도구(커넥터) 목록에 `hyeonsang` 이 보이면 됩니다.
수동 설정은 `설정 → 개발자 → 구성 편집` 에서 `claude_desktop_config.json` 의 `mcpServers` 에 `python install.py` 가 보여 주는 블록을 넣습니다.

### Claude Code

```
claude mcp add --scope user hyeonsang -- python "<설치폴더>\hyeonsang-mcp\server.py"
```
확인: `claude mcp list`

### ChatGPT 데스크톱 앱 · Codex (CLI/IDE)

두 곳이 설정을 함께 씁니다(`~/.codex/config.toml`).
```
python install.py --apply codex
```
또는 ChatGPT 데스크톱 앱에서 `설정 → MCP servers → Add server → STDIO` 를 고르고 명령에 `python`, 인수에 `server.py` 전체 경로를 넣고 저장 후 Restart 합니다.
- **웹 ChatGPT(chatgpt.com)** 는 내 컴퓨터의 프로그램을 직접 실행하지 못하고 **공개 HTTPS 주소**의 원격 MCP 서버만 연결합니다. 쓰려면 아래 "원격(HTTP) 모드"처럼 서버를 띄우고 HTTPS 터널을 붙여야 하며, 터널 주소는 누구나 접근할 수 있으니 권장하지 않습니다. 데스크톱 앱이나 Codex 를 쓰세요.

### Gemini CLI

```
python install.py --apply gemini
```
또는 `gemini mcp add hyeonsang python "<설치폴더>\hyeonsang-mcp\server.py"`. 
Gemini CLI 를 다시 시작하고 `/mcp` 로 `hyeonsang` 이 연결됐는지 봅니다.

### 원격(HTTP) 모드 (선택)

```
python server.py --http 8848            # http://127.0.0.1:8848/mcp  (내 컴퓨터에서만 접속)
```
Streamable HTTP 를 지원하는 앱은 이 주소로 연결할 수 있습니다. 기본 모드는 내 컴퓨터(127.0.0.1)에서만 접속되고, 다른 도메인으로 위장한 요청(Host 검사)과 브라우저 교차 출처(CORS) 요청은 거부합니다.

외부 접속이 꼭 필요하면 토큰을 지정해 `--public` 으로 시작합니다. 토큰이 없으면 시작되지 않고, 모든 요청에 `Authorization: Bearer <토큰>` 이 필요합니다.
```
set HYEONSANG_TOKEN=<16자 이상 무작위 문자열>
python server.py --http 8848 --public
```
HTTPS 터널 없이 `--public` 으로 인터넷에 직접 노출하면 토큰이 평문으로 오갑니다. 가능하면 쓰지 말고 stdio(앱에 등록) 방식을 사용하세요.

## 사용

AI 대화창에서 이렇게 말하면 됩니다.

> 이 공모 당선작을 현상분석 해줘: https://project.seoul.go.kr/view/viewDetailCptt.do?cpttMstSeq=718

또는 MCP 프롬프트 `/hyeonsang` (지원하는 앱에서) 에 URL 입력. AI가 알아서 아래 순서로 도구를 호출합니다.

| 순서 | 도구 | 하는 일 |
|---|---|---|
| 0 | `get_analysis_guide` | 작업 순서와 분석 입력 형식 안내 |
| 1 | `collect_competition` | 공모 개요, 당선작 설명·심사평·종합의견서, 공모자료 받기. 이미지는 백그라운드로 받기 시작 |
| 2 | `download_files` | 이미지 다운로드 진행 확인 |
| 3 | `read_guideline` | 지침서 텍스트 읽기 (공모 목적, 면적표 등) |
| 4 | `view_guideline_pages`, `save_site_image` | 지침서에서 대상지 사진 찾아 잘라 저장 |
| 5 | `view_work_images` | 작품 이미지 확인 |
| 6 | `build_report` | PPT·PDF·HTML(PC용 + 아이패드용) 생성 + 미리보기 |

## 문제 해결

| 증상 | 확인 |
|---|---|
| 앱에 `hyeonsang` 이 안 보임 | 앱 완전 재시작. `python server.py --selftest` 가 모두 OK 인지. 설정의 `command` 가 `python` 대신 `where python` 으로 나온 전체 경로여야 하는 경우가 많음(`install.py` 는 전체 경로를 넣음) |
| `pymupdf 없음` | `python install.py --pip` |
| 이미지가 한동안 `받는 중` | 정상. 사이트가 연속 요청을 막아 1초 간격으로 받아서 155장에 약 6분 걸림. 받는 동안 분석 진행 가능 |
| 한글이 □ 로 나옴 | 한글 폰트가 없는 환경. Windows 는 맑은 고딕, macOS 는 Apple SD Gothic Neo 를 자동 사용. Linux 는 `fonts-nanum` 설치 |
| 도구가 이미지를 못 본다고 함 | 이미지 응답을 지원하지 않는 모델/앱. 이미지 확인 단계(view_*)는 건너뛰고 텍스트 분석만 해도 PPT 는 만들어짐 |
| 결과를 다른 곳에 저장하고 싶음 | 대화에서 `output_dir` 지정, 또는 `HYEONSANG_OUTPUT_DIR` 변경 |

## 참고

- 사이트 구조가 바뀌면 `hyeonsang/site.py` 의 수집 부분을 고쳐야 할 수 있습니다.
- 채점은 심사평과 도판을 근거로 한 AI의 자체 평가이며 공식 심사 점수가 아닙니다.
- 공모 이미지와 문서의 저작권은 각 작품 제출자와 발주처에 있습니다. 개인 분석·학습 용도로 쓰세요.

## 고지 · 면책

- 이 도구는 **비공식 개인 프로젝트**이며 서울특별시 및 프로젝트 서울(project.seoul.go.kr)과 관련이 없습니다.
- 공개된 페이지를 읽기만 하며 로그인·우회를 하지 않습니다. 요청 간격을 두고 있지만, **사이트 이용약관과 수집 정책을 지킬 책임은 사용자에게 있습니다.** 과도한 반복 실행은 삼가세요.
- 수집한 이미지·문서·심사평을 **재배포하지 마세요.** 개인 분석·학습 용도로만 쓰세요.
- 사이트 구조가 바뀌면 동작하지 않을 수 있으며, 이 도구의 사용으로 생기는 결과에 대해 작성자는 책임지지 않습니다.
- 이 저장소에는 키·계정 정보가 없습니다. 이슈나 PR에 개인정보, 토큰, 수집한 자료를 올리지 마세요.

## 라이선스

[MIT](LICENSE). 단, 이 도구로 수집한 공모 자료(이미지·문서·심사평)의 저작권은 각 제출자와 발주처에 있으며 이 라이선스에 포함되지 않습니다.
