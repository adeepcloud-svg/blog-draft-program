"""GUI 진입점 — 더블클릭하면 창이 뜨고 버튼으로 실행한다.

버튼: 네이버 로그인 / 드라이브에서 원고 가져오기 / 원고 검증 /
썸네일 만들기 / 실행 계획 보기 / 키워드 점검 / 쇼핑 링크 미리보기 /
임시저장 실행(실제). 발행 기능은 없다.
- [네이버 로그인]: 프로그램이 관리하는 크롬 창(session.BrowserSession)을
  열어 로그인 페이지를 띄운다. 창을 닫을 필요 없이, 로그인 후 그대로
  ④ 임시저장을 누르면 같은 창에서 임시저장이 이어진다.
- [드라이브에서 가져오기]: 드라이브 동기화/내려받은 폴더·zip 또는 공유 링크에서
  원고를 가져와 패키지 형식으로 변환하고 원고 폴더로 자동 선택한다.
작업은 스레드에서 돌리고 출력은 아래 로그 칸에 실시간으로 보여준다.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import queue
import sys
import threading
import traceback
from pathlib import Path


def _base_dir() -> Path:
    """exe 옆 폴더 (설정 파일·샘플·프로필 탐색 기준). 개발 실행 시에는 cwd."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


SETTINGS_PATH = _base_dir() / "blog-draft-gui-settings.json"
BLOG_CHOICES = ["자동 감지", "buyi-canvas (부의 캔버스)",
                "wondercode (원더코드)", "nakchal (낙찰해적단)",
                "body-revive (바디 리바이브)"]


def _load_settings() -> dict:
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_settings(data: dict) -> None:
    try:
        SETTINGS_PATH.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


class _QueueWriter(io.TextIOBase):
    """print 출력을 GUI 로그 큐로 보내는 스트림."""

    def __init__(self, q: "queue.Queue[str]"):
        self.q = q

    def write(self, s: str) -> int:
        if s:
            self.q.put(s)
        return len(s)

    def flush(self) -> None:
        pass


def main() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, ttk

    from .drive_import import LOGIN_LABELS, default_profile_dir, import_source
    from .session import BrowserSession
    from .updater import check_pending_on_startup

    # 지난번 업데이트 교체가 실패해 남아 있으면, 창을 띄우기 전에
    # 교체를 다시 시도하고 종료한다 (배치가 새 버전을 다시 켠다).
    try:
        if check_pending_on_startup():
            return 0
    except Exception:
        pass

    session = BrowserSession()  # 로그인·임시저장이 같은 크롬 창을 쓴다

    settings = _load_settings()
    root = tk.Tk()
    from .updater import VERSION
    root.title(f"블로그 임시저장 프로그램 v{VERSION}")
    root.geometry("960x980")
    root.minsize(800, 800)

    style = ttk.Style(root)
    try:
        style.theme_use("vista")
    except Exception:
        pass
    font = ("Malgun Gothic", 10)
    font_bold = ("Malgun Gothic", 10, "bold")
    font_title = ("Malgun Gothic", 15, "bold")
    style.configure(".", font=font)
    style.configure("Title.TLabel", font=font_title)
    style.configure("Big.TButton", font=font_bold, padding=(10, 10))
    style.configure("Run.TButton", font=font_bold, padding=(10, 12))
    style.configure("Login.TButton", font=font_bold, padding=(12, 8))

    outer = ttk.Frame(root, padding=14)
    outer.pack(fill="both", expand=True)
    outer.columnconfigure(0, weight=1)
    outer.rowconfigure(16, weight=1)  # 로그 칸

    ttk.Label(outer, text=f"블로그 임시저장 프로그램 v{VERSION}", style="Title.TLabel").grid(
        row=0, column=0, sticky="w")
    ttk.Label(
        outer,
        text="처음 한 번씩만 블로그별로 로그인해 두면, 다음부터는 드라이브 동기화 폴더에서 "
             "원고를 자동으로 가져와 임시저장까지 진행합니다. 발행은 하지 않습니다.",
    ).grid(row=1, column=0, sticky="w", pady=(2, 12))

    # --- 크롬 프로필 + 로그인 버튼 ---
    profile_var = tk.StringVar(
        value=settings.get("profiles_base") or str(_base_dir() / "profiles"))
    ttk.Label(
        outer,
        text="계정별 로그인 폴더 (블로그마다 따로 저장됩니다 — 처음 한 번씩만 로그인하면 됩니다)",
        font=font_bold).grid(row=2, column=0, sticky="w")
    row_profile = ttk.Frame(outer)
    row_profile.grid(row=3, column=0, sticky="ew", pady=(4, 6))
    row_profile.columnconfigure(0, weight=1)
    ttk.Entry(row_profile, textvariable=profile_var).grid(
        row=0, column=0, sticky="ew", padx=(0, 8))

    def browse_profile() -> None:
        picked = filedialog.askdirectory(
            title="계정별 로그인 폴더 선택",
            initialdir=profile_var.get() or str(Path.home()))
        if picked:
            profile_var.set(picked)

    ttk.Button(row_profile, text="폴더 찾아보기", command=browse_profile).grid(
        row=0, column=1)

    row_login = ttk.Frame(outer)
    row_login.grid(row=4, column=0, sticky="ew", pady=(0, 12))

    def do_login_blog(blog: str) -> None:
        from .profiles import BLOG_PROFILES, blog_login_site, ensure_profile
        save_all()
        info = BLOG_PROFILES[blog]
        # profile_var는 profiles 폴더 자체를 가리킨다: 부모를 base로 쓴다.
        base = Path(profile_var.get().strip())
        base = base.parent if base.name == "profiles" else base
        profile = str(ensure_profile(base, blog))
        site = blog_login_site(blog)

        def work() -> int:
            session.open_site(profile, site)
            print(f"{info.name} 로그인 창을 열었습니다. (계정 폴더: {profile})")
            print(f"열린 크롬 창에서 {info.account} 계정으로 직접 로그인하세요. "
                  "비밀번호는 프로그램에 넣지 않습니다.")
            print("★ 처음 한 번만 로그인하면 다음부터는 이 블로그 작업이 "
                  "자동으로 이 계정으로 진행됩니다. 다른 블로그는 그 블로그 "
                  "버튼을 눌러 따로 한 번씩 로그인해 두세요.")
            print("로그인 화면에서 '로그인 상태 유지'를 체크해 두면 창을 "
                  "닫아도 로그인이 유지됩니다. 다른 블로그 로그인 창을 "
                  "열어도 이 창은 닫히지 않습니다.")
            return 0

        run_background(f"{info.name} 로그인 창 열기", work)

    def do_login_drive() -> None:
        save_all()
        profile = str(Path(profile_var.get().strip()) / "drive")
        Path(profile).mkdir(parents=True, exist_ok=True)

        def work() -> int:
            session.open_site(profile, "drive")
            print("구글 드라이브 창을 열었습니다. 직접 로그인하세요.")
            return 0

        run_background("구글 드라이브 열기", work)

    def migrate_legacy() -> None:
        from .profiles import has_legacy_profile, migrate_legacy_profile
        choice = blog_hint()
        if not choice:
            messagebox.showwarning(
                "블로그 선택",
                "기존 로그인 폴더가 어느 블로그 계정인지 먼저 골라주세요.\n"
                "아래 [블로그:]에서 블로그를 선택한 뒤 다시 눌러주세요.")
            return
        if not has_legacy_profile(_base_dir()):
            messagebox.showinfo("이전할 폴더 없음",
                                "기존 chrome-profile 폴더가 없거나 비어 있습니다. "
                                "블로그별 로그인 버튼으로 처음 한 번씩 로그인해 주세요.")
            return
        if not messagebox.askyesno(
                "기존 로그인 이전",
                f"기존 로그인 상태를 {choice} 계정 폴더로 복사합니다.\n"
                "크롬 창이 열려 있으면 먼저 닫아주세요. 계속할까요?"):
            return
        session.close()

        def work() -> int:
            dest = migrate_legacy_profile(_base_dir(), choice)
            print(f"기존 로그인 상태를 복사했습니다: {dest}")
            print("원본 폴더는 그대로 두었습니다. 다른 블로그는 각 버튼으로 "
                  "한 번씩 로그인해 주세요.")
            return 0

        run_background("기존 로그인 이전", work)

    login_buttons = []
    for blog, text in [("buyi-canvas", "부의 캔버스 로그인"),
                       ("wondercode", "원더코드 로그인"),
                       ("nakchal", "낙찰해적단 로그인"),
                       ("body-revive", "바디 리바이브 로그인")]:
        b = ttk.Button(row_login, text=text, style="Login.TButton",
                       command=lambda bkey=blog: do_login_blog(bkey))
        b.pack(side="left", padx=(0, 6))
        login_buttons.append(b)
    b = ttk.Button(row_login, text="구글 드라이브 열기", style="Login.TButton",
                   command=do_login_drive)
    b.pack(side="left", padx=(0, 6))
    login_buttons.append(b)
    b = ttk.Button(row_login, text="기존 로그인 이전", command=migrate_legacy)
    b.pack(side="left")
    login_buttons.append(b)

    # --- 드라이브에서 원고 가져오기 ---
    ttk.Label(outer, text="구글 드라이브 원고 가져오기", font=font_bold).grid(
        row=5, column=0, sticky="w")
    row_drive = ttk.Frame(outer)
    row_drive.grid(row=11, column=0, sticky="ew", pady=(4, 6))
    blog_var = tk.StringVar(value=settings.get("blog_choice", BLOG_CHOICES[0]))
    ttk.Label(row_drive, text="블로그:").pack(side="left", padx=(0, 4))
    ttk.Combobox(row_drive, textvariable=blog_var, values=BLOG_CHOICES,
                 state="readonly", width=24).pack(side="left", padx=(0, 10))

    def blog_hint() -> str | None:
        choice = blog_var.get()
        return None if choice == BLOG_CHOICES[0] else choice.split(" ")[0]

    def import_done(results) -> None:
        if not results:
            return
        paths = [str(r.path) for r in results]
        imported_var.set(paths[0])
        imported_box.configure(values=paths)
        folder_var.set(paths[0])
        log(f"\n가져온 원고 {len(results)}편 — 첫 번째를 원고 폴더로 선택했습니다.\n"
            "아래 [가져온 원고]에서 다른 편을 고를 수 있습니다. "
            "① 원고 검증부터 눌러보세요.\n")
        status_var.set(f"원고 {len(results)}편 가져옴 — ① 원고 검증을 눌러보세요.")

    def run_import(label: str, source: str) -> None:
        out_root = _base_dir() / "원고_가져옴"
        save_all()

        def work() -> int:
            print(f"가져오는 중: {source}")
            print(f"저장 위치: {out_root}")
            results = import_source(source, out_root, blog_hint=blog_hint())
            for r in results:
                print(f"\n✓ {r.title}  [{r.blog}]")
                print(f"  폴더: {r.path}")
                for w in r.warnings:
                    print(f"  ⚠ {w}")
            root.after(0, lambda: import_done(results))
            return 0

        run_background(label, work)

    def import_from_folder() -> None:
        picked = filedialog.askdirectory(
            title="드라이브 원고 폴더 선택 (동기화 폴더 또는 내려받은 폴더)",
            initialdir=str(Path.home()))
        if picked:
            run_import("드라이브 폴더에서 원고 가져오기", picked)

    def import_from_zip() -> None:
        picked = filedialog.askopenfilename(
            title="드라이브에서 내려받은 zip 선택",
            filetypes=[("zip 파일", "*.zip"), ("모든 파일", "*.*")],
            initialdir=str(Path.home()))
        if picked:
            run_import("zip에서 원고 가져오기", picked)

    ttk.Button(row_drive, text="드라이브 폴더 가져오기",
               command=import_from_folder).pack(side="left", padx=(0, 6))
    ttk.Button(row_drive, text="zip 가져오기",
               command=import_from_zip).pack(side="left", padx=(0, 6))

    row_link = ttk.Frame(outer)
    row_link.grid(row=12, column=0, sticky="ew", pady=(0, 6))
    row_link.columnconfigure(1, weight=1)
    ttk.Label(row_link, text="공유 링크:").grid(row=0, column=0, padx=(0, 4))
    link_var = tk.StringVar(value=settings.get("drive_link", ""))
    ttk.Entry(row_link, textvariable=link_var).grid(
        row=0, column=1, sticky="ew", padx=(0, 8))

    def import_from_link() -> None:
        link = link_var.get().strip()
        if not link:
            messagebox.showwarning(
                "링크 확인",
                "구글 드라이브 공유 링크를 붙여넣으세요.\n"
                "(파일/폴더 우클릭 → 공유 → 링크 복사. "
                "'링크가 있는 모든 사용자'로 켜져 있어야 자동으로 받아집니다.\n"
                "비공개면 [구글 드라이브 열기]에서 직접 내려받아 "
                "폴더/zip으로 가져오세요.)")
            return
        run_import("드라이브 링크에서 원고 가져오기", link)

    ttk.Button(row_link, text="링크에서 가져오기",
               command=import_from_link).grid(row=0, column=2)

    row_imported = ttk.Frame(outer)
    row_imported.grid(row=13, column=0, sticky="ew", pady=(0, 12))
    row_imported.columnconfigure(1, weight=1)
    ttk.Label(row_imported, text="가져온 원고:").grid(
        row=0, column=0, padx=(0, 4))
    imported_var = tk.StringVar(value="")
    imported_box = ttk.Combobox(row_imported, textvariable=imported_var,
                                values=[], state="readonly")
    imported_box.grid(row=0, column=1, sticky="ew")
    def _select_imported(_e=None) -> None:
        selected_root["path"] = ""
        try:
            queue_box.selection_clear(0, "end")
        except Exception:
            pass
        folder_var.set(imported_var.get())
        log(f"원고 선택: {imported_var.get()}\n")

    imported_box.bind("<<ComboboxSelected>>", _select_imported)

    # --- 원고 폴더 ---
    folder_var = tk.StringVar(value=settings.get("folder", ""))
    if not folder_var.get():
        sample = _base_dir() / "samples" / "buyi-canvas"
        if sample.is_dir():
            folder_var.set(str(sample))

    ttk.Label(outer, text="원고 폴더 (글 1편 = 폴더 1개)", font=font_bold).grid(
        row=9, column=0, sticky="w")
    row_folder = ttk.Frame(outer)
    row_folder.grid(row=15, column=0, sticky="ew", pady=(4, 10))
    row_folder.columnconfigure(0, weight=1)
    ttk.Entry(row_folder, textvariable=folder_var).grid(
        row=0, column=0, sticky="ew", padx=(0, 8))

    def browse_folder() -> None:
        picked = filedialog.askdirectory(
            title="원고 폴더 선택",
            initialdir=folder_var.get() or str(_base_dir()))
        if picked:
            selected_root["path"] = ""
            folder_var.set(picked)
            log(f"원고 폴더 선택: {picked}\n")

    ttk.Button(row_folder, text="폴더 찾아보기", command=browse_folder).grid(
        row=0, column=1)

    # --- 로그 ---
    log_box = scrolledtext.ScrolledText(
        outer, height=12, wrap="word", font=("Consolas", 10),
        state="disabled")
    log_box.grid(row=16, column=0, sticky="nsew", pady=(0, 10))

    def log(text: str) -> None:
        log_box.configure(state="normal")
        log_box.insert("end", text)
        # 로그가 무한히 쌓이면 램 4GB에서 UI가 버벅인다 — 최근 것만 유지.
        try:
            lines = int(log_box.index("end-1c").split(".")[0])
            if lines > 2000:
                log_box.delete("1.0", f"{lines - 1500}.0")
        except Exception:
            pass
        log_box.see("end")
        log_box.configure(state="disabled")

    status_var = tk.StringVar(
        value="준비됨 — 처음이면 블로그별 로그인부터, 그다음 동기화 폴더를 지정하세요.")
    ttk.Label(outer, textvariable=status_var).grid(
        row=13, column=0, sticky="w", pady=(10, 0))

    def save_all() -> None:
        data = dict(settings)  # update_url 등 기존 설정 유지
        data.update({"folder": folder_var.get().strip(),
                        "profiles_base": profile_var.get().strip(),
                        "sync_dir": sync_var.get().strip(),
                        "drive_link": link_var.get().strip(),
                        "blog_choice": blog_var.get()})
        try:
            data.update({"doc_link": doc_link_var.get().strip(),
                         "doc_title": doc_title_var.get().strip()})
        except NameError:
            pass  # Doc 섹션이 아직 만들어지기 전 호출
        settings.update(data)
        _save_settings(data)

    # --- 실행 공통 ---
    out_queue: "queue.Queue[str]" = queue.Queue()
    buttons: list = list(login_buttons)
    running = {"on": False}

    def set_running(on: bool, label: str = "") -> None:
        running["on"] = on
        for b in buttons:
            b.configure(state="disabled" if on else "normal")
        status_var.set(f"실행 중: {label} ..." if on else "준비됨")

    def poll_queue() -> None:
        # 한 번에 모아 한 번만 그린다 (줄마다 insert하면 렉).
        chunks = []
        try:
            while True:
                chunks.append(out_queue.get_nowait())
        except queue.Empty:
            pass
        if chunks:
            log("".join(chunks))
        root.after(200, poll_queue)

    def run_background(label: str, fn) -> None:
        """폴더 없이도 되는 작업 (드라이브 가져오기 등)."""
        if running["on"]:
            return
        set_running(True, label)
        log(f"\n===== {label} =====\n")

        def worker() -> None:
            writer = _QueueWriter(out_queue)
            code = 1
            try:
                with contextlib.redirect_stdout(writer), \
                        contextlib.redirect_stderr(writer):
                    code = fn()
            except Exception as e:
                out_queue.put(f"✗ {e}\n")
                # DraftAbort 등 예상된 중단 사유는 한 줄이면 충분하다.
                # (로그인 창 닫힘 같은 상황에서 긴 traceback이 뜨던 문제)
                if type(e).__name__ not in ("DraftAbort", "DriveImportError"):
                    out_queue.put(traceback.format_exc())
            finally:
                out_queue.put(
                    f"----- {label} {'완료' if code == 0 else '중단/실패'} "
                    f"(코드 {code}) -----\n")
                root.after(0, lambda: set_running(False))

        threading.Thread(target=worker, daemon=True).start()

    def run_task(label: str, fn) -> None:
        # 큐에서 고른 원고가 있으면 검증·실행 대상을 그 원고로 맞춘다.
        try:
            sel = queue_box.curselection()
            if sel and sel[0] < len(queue_items):
                item = queue_items[sel[0]]
                selected_root["path"] = str(item.root)
                folder_var.set(str(item.root))
        except Exception:
            pass
        folder = folder_var.get().strip()
        if not folder or not Path(folder).is_dir():
            messagebox.showwarning(
                "폴더 확인", "원고 폴더를 먼저 선택하세요.\n"
                "(드라이브에서 가져오거나, meta.yaml과 post.md가 들어 있는 폴더)")
            return
        save_all()
        run_background(label, lambda: (print(f"폴더: {folder}"), fn(folder))[1])

    def cli_cmd(name: str):
        from .cli import COMMANDS
        return COMMANDS[name]

    def do_execute(folder: str) -> int:
        from .package import load_package
        from .profiles import ensure_profile
        pkg = load_package(folder)
        if pkg.blog not in ("buyi-canvas", "wondercode", "nakchal",
                            "body-revive"):
            print(f"✗ 원고의 블로그를 알 수 없습니다: {pkg.blog!r}")
            return 1
        base = Path(profile_var.get().strip())
        base = base.parent if base.name == "profiles" else base
        profile = str(ensure_profile(base, pkg.blog))
        os.environ["DRAFT_CHROME_PROFILE"] = profile
        print(f"{pkg.blog_info.get('name', pkg.blog)} 계정 폴더로 진행합니다.")
        return session.execute_package(folder, profile)

    def confirm_execute() -> None:
        if running["on"]:
            return
        ok = messagebox.askyesno(
            "실제 임시저장 확인",
            "로그인한 크롬 창에서 임시저장까지 실행합니다. (발행은 안 합니다)\n\n"
            "· 원고 블로그의 계정 폴더로 자동 진행됩니다 (계정 전환 불필요).\n"
            "· 그 블로그를 아직 로그인 안 했으면 로그인 화면이 뜹니다.\n"
            "  로그인한 뒤 ④를 다시 눌러주세요 (처음 한 번만).\n"
            "· 임시저장 목록에 같은 글이 이미 있지 않나요? (중복 방지)\n\n"
            "계속할까요?")
        if ok:
            run_task("④ 임시저장 실행 (실제)", do_execute)

    def open_folder() -> None:
        folder = folder_var.get().strip()
        if folder and Path(folder).is_dir():
            try:
                os.startfile(folder)  # Windows 전용
            except Exception as e:
                messagebox.showerror("열기 실패", str(e))
        else:
            messagebox.showwarning("폴더 확인", "원고 폴더를 먼저 선택하세요.")


    # --- 드라이브 동기화 폴더 + 전체 큐 실행 ---
    sync_var = tk.StringVar(value=settings.get("sync_dir", ""))
    queue_items: list = []
    selected_root = {"path": ""}   # 큐에서 고른 원고 (새로고침에도 유지)
    seen_warnings: set = set()     # 이미 보여준 경고 (반복 출력 방지)
    last_fingerprint = {"value": None}
    ttk.Label(outer, text="드라이브 동기화 폴더 (지정하면 새 원고를 자동으로 가져옵니다)",
              font=font_bold).grid(row=5, column=0, sticky="w")
    row_sync = ttk.Frame(outer)
    row_sync.grid(row=6, column=0, sticky="ew", pady=(4, 6))
    row_sync.columnconfigure(0, weight=1)
    ttk.Entry(row_sync, textvariable=sync_var).grid(
        row=0, column=0, sticky="ew", padx=(0, 8))

    def browse_sync() -> None:
        picked = filedialog.askdirectory(
            title="구글 드라이브 동기화 폴더 선택",
            initialdir=sync_var.get() or str(Path.home()))
        if picked:
            sync_var.set(picked)
            save_all()
            refresh_queue()

    ttk.Button(row_sync, text="폴더 찾아보기", command=browse_sync).grid(
        row=0, column=1)
    row_queue_btns = ttk.Frame(outer)
    row_queue_btns.grid(row=7, column=0, sticky="ew", pady=(0, 6))

    queue_box = tk.Listbox(outer, height=6, font=("Malgun Gothic", 10))
    queue_box.grid(row=8, column=0, sticky="ew", pady=(0, 4))
    queue_status_var = tk.StringVar(
        value="동기화 폴더를 지정하면 원고 목록이 여기에 자동으로 나타납니다.")
    ttk.Label(outer, textvariable=queue_status_var).grid(
        row=9, column=0, sticky="w", pady=(0, 12))

    def _queue_paths():
        return (_base_dir() / "원고_가져옴",
                _base_dir() / "queue-state.json")

    def _select_queue_item(_event=None) -> None:
        sel = queue_box.curselection()
        if not sel or sel[0] >= len(queue_items):
            return
        item = queue_items[sel[0]]
        selected_root["path"] = str(item.root)
        folder_var.set(str(item.root))
        for choice in BLOG_CHOICES[1:]:
            if choice.split(" ")[0] == item.blog:
                blog_var.set(choice)
                break
        queue_status_var.set(
            f"선택한 원고: [{item.blog}] {item.title} — "
            "① 검증·④ 임시저장은 이 원고를 기준으로 진행합니다.")
        log(f"원고 선택: [{item.blog}] {item.title}\n  폴더: {item.root}\n")

    queue_box.bind("<<ListboxSelect>>", _select_queue_item)

    def _show_queue(items) -> None:
        # 새로고침이 목록을 다시 그려도 고른 원고를 잃지 않는다.
        # (2026-12-17: 자동 새로고침이 선택을 지워 검증이 이전
        #  원더코드 원고를 대상으로 돌아간 실사용 버그)
        keep = selected_root["path"] or folder_var.get().strip()
        queue_items.clear()
        queue_items.extend(items)
        queue_box.delete(0, "end")
        marks = {"pending": "대기", "done": "완료", "failed": "실패",
                 "needs_login": "로그인 필요"}
        for it in items:
            queue_box.insert(
                "end",
                f"[{marks.get(it.status, it.status)}] {it.date or '날짜없음'} "
                f"{it.blog} — {it.title}")
        pending = sum(1 for i in items if i.status == "pending")
        chosen = next((i for i in items if str(i.root) == keep), None)
        if chosen is not None:
            idx = items.index(chosen)
            queue_box.selection_set(idx)
            queue_box.see(idx)
            selected_root["path"] = str(chosen.root)
            folder_var.set(str(chosen.root))
            queue_status_var.set(
                f"선택한 원고: [{chosen.blog}] {chosen.title} — "
                "① 검증·④ 임시저장은 이 원고를 기준으로 진행합니다.")
        else:
            queue_status_var.set(
                f"원고 {len(items)}편 (대기 {pending}편) — "
                "[오늘 원고 전부 실행]을 누르면 순서대로 임시저장합니다.")

    def refresh_queue(quiet: bool = False) -> None:
        sync = sync_var.get().strip()
        if not sync or not Path(sync).is_dir():
            if not quiet:
                messagebox.showwarning(
                    "폴더 확인",
                    "구글 드라이브 동기화 폴더를 먼저 지정하세요.\n"
                    "(드라이브 데스크톱 앱이 동기화하는 폴더입니다. "
                    "없으면 아래 가져오기 버튼을 쓰세요.)")
            return
        save_all()
        out_root, state_path = _queue_paths()
        before = {(i.blog, i.title, i.date) for i in queue_items
                  if i.status == "pending"}

        def work() -> int:
            from .draft_queue import scan_sync_folder, sync_fingerprint
            items = scan_sync_folder(sync, out_root, state_path)
            last_fingerprint["value"] = sync_fingerprint(sync, out_root)
            # 경고는 처음 보는 것만, 최대 20줄까지. 같은 경고를
            # 새로고침마다 500줄씩 다시 찍으면 로그가 넘치고 렉이 걸린다.
            fresh = []
            total_warnings = 0
            for it in items:
                for w in it.warnings:
                    total_warnings += 1
                    key = f"{it.title}: {w}"
                    if key not in seen_warnings:
                        seen_warnings.add(key)
                        fresh.append(key)
            for key in fresh[:20]:
                print(f"⚠ {key}")
            if total_warnings:
                print(f"원고 경고 총 {total_warnings}건"
                      + (f" (새 경고 {len(fresh)}건 표시, 나머지는 이전과 동일해 생략)"
                         if len(fresh) < total_warnings else "")
                      + " — 원고별 경고는 ① 검증에서 확인할 수 있습니다.")
            root.after(0, lambda: _show_queue(items))
            new = {(i.blog, i.title, i.date) for i in items
                   if i.status == "pending"} - before
            if new:
                print(f"새 원고 {len(new)}편을 큐에 넣었습니다.")
            elif not quiet:
                print(f"큐 새로고침 완료: 원고 {len(items)}편")
            return 0

        run_background("원고 큐 새로고침", work)

    def run_queue(today_only: bool) -> None:
        if running["on"]:
            return
        sync = sync_var.get().strip()
        if not sync or not Path(sync).is_dir():
            messagebox.showwarning("폴더 확인",
                                   "동기화 폴더를 먼저 지정하세요.")
            return
        label = "오늘 원고 전부 실행" if today_only else "대기 원고 전부 실행"
        if not messagebox.askyesno(
                label,
                "원고를 블로그 순서대로 임시저장까지 진행합니다. "
                "(발행은 안 합니다)\n"
                "로그인이 풀린 계정이 있으면 그 원고만 건너뛰고 "
                "나머지는 계속 진행한 뒤 알려드립니다.\n\n계속할까요?"):
            return
        save_all()
        out_root, state_path = _queue_paths()

        def work() -> int:
            from .draft_queue import (filter_today, format_queue_report,
                                      mark_done, mark_failed,
                                      scan_sync_folder)
            from .profiles import ensure_profile
            items = scan_sync_folder(sync, out_root, state_path)
            root.after(0, lambda: _show_queue(items))
            targets = [i for i in items if i.status == "pending"]
            if today_only:
                targets = filter_today(targets, only_pending=True)
                if not targets:
                    print("오늘 날짜 원고가 없습니다. 날짜가 지난 대기 원고는 "
                          "[대기 원고 전부 실행]으로 진행할 수 있습니다.")
                    return 0
            if not targets:
                print("실행할 대기 원고가 없습니다. (이미 임시저장한 원고는 "
                      "중복 방지를 위해 건너뜁니다)")
                return 0
            base = Path(profile_var.get().strip())
            base = base.parent if base.name == "profiles" else base
            by_root = {str(i.root): i for i in targets}
            payload = [{"root": str(i.root),
                        "profile": str(ensure_profile(base, i.blog)),
                        "blog": i.blog} for i in targets]
            print(f"{len(payload)}편을 순서대로 임시저장합니다: " +
                  ", ".join(f"{i.blog} {i.title}" for i in targets))

            def on_result(result) -> None:
                item = by_root.get(str(result.get("root")))
                if item is None:
                    return
                try:
                    if result.get("status") == "done":
                        mark_done(state_path, item)
                    elif result.get("status") == "needs_login":
                        mark_failed(state_path, item, "needs_login",
                                    result.get("reason", ""))
                    else:
                        mark_failed(state_path, item, "failed",
                                    result.get("reason", ""))
                except Exception as e:
                    print(f"⚠ 상태 기록 실패 ({item.title}): {e}")

            results = session.execute_queue(payload, on_result=on_result)
            for r in results:
                item = by_root.get(str(r.get("root")))
                if item is not None:
                    r.setdefault("checklist", [])
                    r["date"] = item.date
            print("\n" + format_queue_report(results))
            items2 = scan_sync_folder(sync, out_root, state_path)
            root.after(0, lambda: _show_queue(items2))
            return 0 if all(r.get("status") == "done" for r in results) else 1

        run_background(label, work)

    for text, cmd in [("큐 새로고침", lambda: refresh_queue()),
                      ("★ 오늘 원고 전부 실행", lambda: run_queue(True)),
                      ("대기 원고 전부 실행", lambda: run_queue(False))]:
        b = ttk.Button(row_queue_btns, text=text, style="Big.TButton",
                       command=cmd)
        b.pack(side="left", padx=(0, 8))
        buttons.append(b)
    for child in row_sync.winfo_children():
        if isinstance(child, ttk.Button):
            buttons.append(child)

    def _watch_sync() -> None:
        # 5분마다 가벼운 변경 감지만 하고, 바뀐 경우에만 전체 스캔한다.
        # (1분마다 전체 스캔+경고 출력이 램 4GB에서 렉을 만들었다)
        sync = sync_var.get().strip()
        if sync and Path(sync).is_dir() and not running["on"]:
            def check() -> None:
                try:
                    from .draft_queue import sync_fingerprint
                    out_root, _state = _queue_paths()
                    fp = sync_fingerprint(sync, out_root)
                except Exception:
                    return
                if fp and fp != last_fingerprint["value"] \
                        and not running["on"]:
                    root.after(0, lambda: refresh_queue(quiet=True))
            threading.Thread(target=check, daemon=True).start()
        root.after(300000, _watch_sync)

    root.after(300000, _watch_sync)
    if sync_var.get().strip() and Path(sync_var.get().strip()).is_dir():
        root.after(800, lambda: refresh_queue(quiet=True))

    # --- 버튼 줄 ---
    row_btns = ttk.Frame(outer)
    row_btns.grid(row=17, column=0, sticky="ew")
    for i in range(4):
        row_btns.columnconfigure(i, weight=1)

    def _plan(folder: str) -> int:
        from .runner import run_package
        return run_package(folder, execute_flag=False)

    def do_validate(folder: str) -> int:
        from .package import load_package
        try:
            pkg = load_package(folder)
            print(f"검증 대상: [{pkg.blog}] {pkg.title or pkg.raw_title}")
        except Exception as e:
            print(f"검증 대상 원고를 읽지 못했습니다: {e}")
        return cli_cmd("validate")(folder)

    specs = [
        ("① 원고 검증", lambda: run_task("① 원고 검증", do_validate)),
        ("② 썸네일 만들기", lambda: run_task("② 썸네일 만들기", cli_cmd("thumb"))),
        ("③ 실행 계획 보기", lambda: run_task("③ 실행 계획 보기", _plan)),
        ("④ 임시저장 실행", confirm_execute),
    ]
    for i, (text, cmd) in enumerate(specs):
        b = ttk.Button(row_btns, text=text, command=cmd,
                       style="Run.TButton" if i == 3 else "Big.TButton")
        b.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0))
        buttons.append(b)

    row_btns2 = ttk.Frame(outer)
    row_btns2.grid(row=19, column=0, sticky="ew", pady=(8, 0))
    def do_update() -> None:
        def work() -> int:
            from .updater import run_update_check
            code = run_update_check(settings, _base_dir())
            if code == 2:
                # 업데이트 준비 완료 — 바로 재시작할지 물어본다.
                # (창을 안 닫고 계속 쓰면 옛 버전이 그대로 돌아간다.)
                def ask_restart() -> None:
                    if messagebox.askyesno(
                            "업데이트 준비 완료",
                            "새 버전을 받았습니다. 지금 재시작해서 "
                            "업데이트할까요?\n"
                            "(재시작하면 새 버전으로 자동으로 다시 켜집니다. "
                            "나중에 하려면 이 창을 닫을 때 적용됩니다.)"):
                        _on_close()
                root.after(0, ask_restart)
            return 0 if code == 2 else code
        run_background("업데이트 확인", work)

    small_specs = [
        ("업데이트 확인", do_update),
        ("키워드 점검", lambda: run_task("키워드 점검", cli_cmd("keyword"))),
        ("쇼핑 링크 미리보기", lambda: run_task("쇼핑 링크 미리보기",
                                           cli_cmd("shopping"))),
        ("원고 폴더 열기", open_folder),
        ("로그 지우기", lambda: (log_box.configure(state="normal"),
                              log_box.delete("1.0", "end"),
                              log_box.configure(state="disabled"))),
    ]
    for i, (text, cmd) in enumerate(small_specs):
        b = ttk.Button(row_btns2, text=text, command=cmd)
        b.pack(side="left", padx=(0, 6))
        buttons.append(b)
    # 가져오기 버튼들도 실행 중에는 잠근다
    for child in list(row_drive.winfo_children()) + \
            list(row_link.winfo_children()):
        if isinstance(child, ttk.Button):
            buttons.append(child)

    # --- Google Docs 복사·붙여넣기 임시저장 (네이버 블로그만) ---
    ttk.Label(
        outer,
        text="Google Docs 복사·붙여넣기 임시저장 (부의 캔버스·원더코드만, "
             "위 [블로그:]에서 선택)",
        font=font_bold).grid(row=20, column=0, sticky="w", pady=(14, 0))
    row_doc = ttk.Frame(outer)
    row_doc.grid(row=21, column=0, sticky="ew", pady=(4, 6))
    row_doc.columnconfigure(1, weight=1)
    ttk.Label(row_doc, text="Doc 링크:").grid(row=0, column=0, padx=(0, 4))
    doc_link_var = tk.StringVar(value=settings.get("doc_link", ""))
    ttk.Entry(row_doc, textvariable=doc_link_var).grid(
        row=0, column=1, sticky="ew", padx=(0, 8))
    ttk.Label(row_doc, text="제목(선택):").grid(row=0, column=2, padx=(0, 4))
    doc_title_var = tk.StringVar(value=settings.get("doc_title", ""))
    ttk.Entry(row_doc, textvariable=doc_title_var, width=28).grid(
        row=0, column=3, sticky="ew")

    def confirm_doc_paste() -> None:
        if running["on"]:
            return
        blog = blog_hint()
        if blog not in ("buyi-canvas", "wondercode"):
            messagebox.showwarning(
                "블로그 선택",
                "Doc 복사·붙여넣기는 네이버 블로그만 됩니다.\n"
                "위 [블로그:]에서 부의 캔버스나 원더코드를 골라주세요.")
            return
        doc_link = doc_link_var.get().strip()
        if not doc_link:
            messagebox.showwarning(
                "링크 확인",
                "Google Docs 문서 링크를 붙여넣으세요.\n"
                "(Doc을 열고 주소창의 docs.google.com/document/d/... "
                "링크를 복사하면 됩니다.)")
            return
        if not messagebox.askyesno(
                "Doc 복사·붙여넣기 임시저장 확인",
                "Doc을 열어 전체 복사한 뒤 네이버 본문에 그대로 "
                "붙여넣고, 번호 소제목을 인용구(왼쪽 세로 바) "
                "형식으로 바꿔 임시저장까지 실행합니다. "
                "(발행은 안 합니다)\n\n"
                "· 구글·네이버 로그인은 직접 해 둔 상태를 씁니다. "
                "로그인이 풀려 있으면 로그인 화면에서 직접 로그인한 "
                "뒤 다시 눌러주세요.\n"
                "· 제목 칸이 비어 있으면 Doc 문서 제목을 씁니다.\n"
                "· 카테고리·주제는 블로그 기본값으로 설정하고, "
                "태그는 발행 전 직접 넣어주세요.\n"
                "· 임시저장 목록에 같은 글이 이미 있지 않나요? "
                "(중복 방지)\n\n계속할까요?"):
            return
        save_all()
        from .profiles import ensure_profile
        base = Path(profile_var.get().strip())
        base = base.parent if base.name == "profiles" else base
        blog_profile = str(ensure_profile(base, blog))
        drive_profile = str(Path(profile_var.get().strip()) / "drive")
        Path(drive_profile).mkdir(parents=True, exist_ok=True)
        title = doc_title_var.get().strip()
        from .drive_import import BLOG_DEFAULTS
        defaults = BLOG_DEFAULTS.get(blog, {})

        def work() -> int:
            return session.execute_doc_paste(
                doc_link, blog, drive_profile, blog_profile,
                title=title, category=defaults.get("category", ""),
                topic=defaults.get("topic", ""))

        run_background("Doc 복사·붙여넣기 임시저장", work)

    row_doc_btn = ttk.Frame(outer)
    row_doc_btn.grid(row=22, column=0, sticky="ew")
    doc_paste_btn = ttk.Button(
        row_doc_btn, text="Doc 그대로 복사해 임시저장",
        style="Run.TButton", command=confirm_doc_paste)
    doc_paste_btn.pack(side="left", padx=(0, 8))
    buttons.append(doc_paste_btn)
    ttk.Label(
        row_doc_btn,
        text="본문은 타이핑하지 않고 Doc에서 복사해 붙여넣습니다. "
             "소제목 변환이 안 된 줄은 로그 체크리스트에 남습니다.").pack(
        side="left")

    log("안녕하세요! 처음에는 블로그별 로그인 버튼을 하나씩 눌러 "
        "각 계정으로 한 번씩만 로그인해 두세요.\n"
        "★ 그다음부터는 드라이브 동기화 폴더만 지정하면 원고를 자동으로 "
        "가져와 계정을 오가며 임시저장까지 진행합니다.\n"
        "발행은 직접 하셔야 합니다 (프로그램은 임시저장까지만).\n")
    try:
        from .profiles import has_legacy_profile as _has_legacy
        if _has_legacy(_base_dir()):
            log("기존 로그인 폴더(chrome-profile)가 있습니다. 그 계정이 "
                "어느 블로그인지 아래 [블로그:]에서 고르고 "
                "[기존 로그인 이전]을 누르면 복사해 드립니다.\n")
    except Exception:
        pass
    poll_queue()

    def _auto_update_check() -> None:
        try:
            from .updater import VERSION as _V, check_update
            manifest = check_update(settings)
        except Exception:
            return  # 서버 없음/오프라인이면 조용히 넘어간다
        if manifest:
            out_queue.put(
                f"\n🔔 새 버전 {manifest['version']}이 있습니다 (현재 v{_V}). "
                "아래 [업데이트 확인] 버튼을 누르면 자동으로 받아 교체합니다.\n")

    threading.Thread(target=_auto_update_check, daemon=True).start()

    def _on_close() -> None:
        session.close()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", _on_close)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
