"""현상분석 MCP 설치 도우미.

  python install.py                       # 설정 내용만 보여준다 (아무것도 바꾸지 않음)
  python install.py --apply claude-desktop
  python install.py --apply gemini
  python install.py --apply codex
  python install.py --apply claude-code   # Claude Code용 SKILL.md 설치 + 명령어 안내
  python install.py --apply skill         # Claude Code/Codex/Gemini 스킬(SKILL.md)만 설치
  python install.py --apply all           # 위 모두 적용
  python install.py --pip                 # 필요한 라이브러리 설치

--apply 는 설정 파일을 바꾸기 전에 같은 폴더에 .bak 백업을 만들고, 기존 다른 서버 설정은 그대로 둔다.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER = str(HERE / "server.py")
SKILL_SRC = HERE / "SKILL.md"
SKILL_NAME = "현상분석"
PY = sys.executable
NAME = "hyeonsang"
OUT = os.environ.get("HYEONSANG_OUTPUT_DIR") or (r"G:\내 드라이브\현상설계 분석" if os.path.isdir(r"G:\내 드라이브") else str(Path.home() / "현상설계 분석"))


def entry():
    return {"command": PY, "args": [SERVER], "env": {"HYEONSANG_OUTPUT_DIR": OUT, "PYTHONIOENCODING": "utf-8"}}


def claude_desktop_path():
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", str(Path.home() / "AppData/Roaming"))) / "Claude" / "claude_desktop_config.json"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Claude/claude_desktop_config.json"
    return Path.home() / ".config/Claude/claude_desktop_config.json"


def gemini_path():
    return Path.home() / ".gemini" / "settings.json"


def codex_path():
    return Path.home() / ".codex" / "config.toml"


def skill_paths(target):
    mapping = {
        "claude-code": Path.home() / ".claude" / "skills" / SKILL_NAME / "SKILL.md",
        "codex": Path.home() / ".codex" / "skills" / SKILL_NAME / "SKILL.md",
        "gemini": Path.home() / ".gemini" / "skills" / SKILL_NAME / "SKILL.md",
    }
    return mapping.get(target)


def apply_skill(targets):
    if not SKILL_SRC.exists():
        print(f"[건너뜀] SKILL.md 없음: {SKILL_SRC}")
        return
    for t in targets:
        dst = skill_paths(t)
        if not dst:
            continue
        b = backup(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SKILL_SRC, dst)
        print(f"[OK] 스킬({t}): {dst}" + (f" (백업: {b.name})" if b else " (새로 만듦)"))


def toml_block():
    def q(s):
        return json.dumps(s, ensure_ascii=False)  # TOML 기본 문자열은 JSON 이스케이프와 호환
    return (f"\n[mcp_servers.{NAME}]\ncommand = {q(PY)}\nargs = [{q(SERVER)}]\n"
            f"env = {{ HYEONSANG_OUTPUT_DIR = {q(OUT)}, PYTHONIOENCODING = \"utf-8\" }}\n"
            "startup_timeout_sec = 30\ntool_timeout_sec = 240\n")


def backup(p):
    if p.exists():
        b = p.with_suffix(p.suffix + ".bak")
        shutil.copy2(p, b)
        return b


def apply_json(path, label):
    data = {}
    if path.exists():
        raw = path.read_text(encoding="utf-8-sig").strip()
        data = json.loads(raw) if raw else {}
    b = backup(path)
    data.setdefault("mcpServers", {})[NAME] = entry()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] {label}: {path}" + (f" (백업: {b.name})" if b else " (새로 만듦)"))


def apply_codex():
    p = codex_path()
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    if f"[mcp_servers.{NAME}]" in text:
        print(f"[건너뜀] Codex: 이미 [mcp_servers.{NAME}] 가 있습니다 → {p}")
        return
    b = backup(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text.rstrip() + "\n" + toml_block(), encoding="utf-8")
    print(f"[OK] ChatGPT 데스크톱·Codex: {p}" + (f" (백업: {b.name})" if b else " (새로 만듦)"))


def show():
    print(f"Python : {PY}\n서버   : {SERVER}\n결과 폴더 기본값: {OUT}\n")
    print("=== Claude Desktop → " + str(claude_desktop_path()))
    print(json.dumps({"mcpServers": {NAME: entry()}}, ensure_ascii=False, indent=2))
    print("\n=== Claude Code (터미널에서 한 줄)")
    print(f'claude mcp add --scope user {NAME} -e HYEONSANG_OUTPUT_DIR="{OUT}" -- "{PY}" "{SERVER}"')
    print("\n=== Gemini CLI → " + str(gemini_path()))
    print(json.dumps({"mcpServers": {NAME: entry()}}, ensure_ascii=False, indent=2))
    print("  또는: gemini mcp add " + NAME + f' "{PY}" "{SERVER}"')
    print("\n=== ChatGPT 데스크톱 · Codex → " + str(codex_path()))
    print(toml_block())
    print("실제로 적용하려면: python install.py --apply <claude-desktop|claude-code|gemini|codex|skill|all>")


def main():
    a = sys.argv[1:]
    if "--pip" in a:
        sys.exit(subprocess.call([PY, "-m", "pip", "install", "-r", str(HERE / "requirements.txt")]))
    if "--apply" in a:
        t = a[a.index("--apply") + 1] if len(a) > a.index("--apply") + 1 else "all"
        valid = ("claude-desktop", "claude-code", "gemini", "codex", "skill", "all")
        if t not in valid:
            print(f"대상은 {', '.join(valid)} 중 하나입니다.")
            sys.exit(2)
        if t in ("claude-desktop", "all"):
            apply_json(claude_desktop_path(), "Claude Desktop")
        if t in ("gemini", "all"):
            apply_json(gemini_path(), "Gemini CLI")
            apply_skill(["gemini"])
        if t in ("codex", "all"):
            apply_codex()
            apply_skill(["codex"])
        if t in ("claude-code", "all"):
            apply_skill(["claude-code"])
        if t == "skill":
            apply_skill(["claude-code", "codex", "gemini"])
        print("\n설정한 앱을 완전히 종료했다가 다시 실행하세요. Claude Code MCP 등록이 아직이면 아래 한 줄을 실행하세요:")
        print(f'  claude mcp add --scope user {NAME} -e HYEONSANG_OUTPUT_DIR="{OUT}" -- "{PY}" "{SERVER}"')
        return
    show()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
