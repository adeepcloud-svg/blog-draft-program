"""꼼꼼이 PC 진단 - 블루스크린·느림 원인 찾기 (읽기 전용 진단 + 안전한 임시파일 정리만)"""
import os, sys, json, shutil, platform, subprocess, threading, time
from datetime import datetime, timedelta
from pathlib import Path

VERSION = "1.0.0"
IS_WIN = sys.platform.startswith("win")

def human(n):
    try: n = float(n)
    except Exception: return "?"
    for u in ["B","KB","MB","GB","TB"]:
        if abs(n) < 1024: return f"{n:.1f}{u}"
        n /= 1024
    return f"{n:.1f}PB"

def ps(script, timeout=25):
    """PowerShell 실행 (창 숨김). 실패하면 빈 문자열."""
    if not IS_WIN: return ""
    try:
        r = subprocess.run(
            ["powershell","-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-Command",script],
            capture_output=True, text=True, timeout=timeout,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return (r.stdout or "").strip()
    except Exception:
        return ""

def section(title): return f"\n■ {title}\n" + "-"*40

def diag_system():
    lines = [section("컴퓨터 기본 정보")]
    lines.append(f"윈도우: {platform.platform()}")
    if IS_WIN:
        out = ps("Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber,LastBootUpTime | ConvertTo-Json -Compress")
        try:
            d = json.loads(out)
            lines.append(f"버전: {d.get('Caption','')} (빌드 {d.get('BuildNumber','')})")
            lines.append(f"마지막 부팅: {d.get('LastBootUpTime','')}")
        except Exception: pass
        cpu = ps("(Get-CimInstance Win32_Processor).Name")
        if cpu: lines.append(f"CPU: {cpu}")
        hotfix = ps("Get-HotFix | Sort-Object InstalledOn -Descending | Select-Object -First 1 | ForEach-Object { \"$($_.HotFixID) $($_.InstalledOn)\" }")
        lines.append(f"최근 윈도우 업데이트: {hotfix or '확인 불가 (관리자 권한 필요할 수 있음)'}")
        reboot = ps("if ((Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\RebootRequired') -or (Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Component Based Servicing\\RebootPending')) {'예'} else {'아니오'}")
        if reboot: lines.append(f"재시작 대기 중인 업데이트: {reboot}")
    return "\n".join(lines)

def diag_bluescreen():
    lines = [section("블루스크린 기록 (최근 90일)")]
    if not IS_WIN:
        lines.append("윈도우에서만 확인 가능"); return "\n".join(lines)
    script = r"""
$since = (Get-Date).AddDays(-90)
$ev = Get-WinEvent -FilterHashtable @{LogName='System'; Id=1001; StartTime=$since} -ErrorAction SilentlyContinue |
  Where-Object { $_.ProviderName -match 'BugCheck|WER-SystemErrorReporting' } | Select-Object -First 15
if ($ev) { $ev | ForEach-Object { "$($_.TimeCreated.ToString('yyyy-MM-dd HH:mm')) | $($_.Message -replace '\r?\n',' ' | ForEach-Object { if ($_.Length -gt 220) { $_.Substring(0,220) } else { $_ } })" } }
else { 'NOEVENTS' }
"""
    out = ps(script, timeout=40)
    if not out or out == "NOEVENTS":
        lines.append("최근 90일 블루스크린(BugCheck) 기록이 없거나, 권한 때문에 읽지 못했습니다.")
        lines.append("※ 기록이 없어도 강제 종료·전원 문제일 수 있어 아래 항목도 같이 봐주세요.")
    else:
        lines.append(out)
    kp = ps(r"$since=(Get-Date).AddDays(-90); $e=Get-WinEvent -FilterHashtable @{LogName='System'; Id=41; StartTime=$since} -ErrorAction SilentlyContinue; if($e){'최근 90일 비정상 종료(Kernel-Power 41): '+$e.Count+'회, 마지막 '+$e[0].TimeCreated.ToString('yyyy-MM-dd HH:mm')}else{'최근 90일 비정상 종료 기록 없음'}", timeout=40)
    if kp: lines.append(kp)
    # 미니덤프 파일
    dump_dir = Path(os.environ.get("SystemRoot","C:\\Windows"))/"Minidump"
    try:
        dumps = sorted(dump_dir.glob("*.dmp"), key=lambda p:p.stat().st_mtime, reverse=True)[:5]
        if dumps:
            lines.append("덤프 파일: " + ", ".join(f"{p.name} ({datetime.fromtimestamp(p.stat().st_mtime):%Y-%m-%d})" for p in dumps))
        else:
            lines.append("덤프 파일: 없음 (블루스크린 때 덤프가 안 남았을 수 있음)")
    except Exception:
        lines.append("덤프 파일: 확인 불가 (권한)")
    return "\n".join(lines)

def diag_memory():
    lines = [section("메모리 (램) 사용량")]
    if IS_WIN:
        out = ps("Get-CimInstance Win32_OperatingSystem | Select-Object TotalVisibleMemorySize,FreePhysicalMemory | ConvertTo-Json -Compress")
        try:
            d=json.loads(out); total=d["TotalVisibleMemorySize"]*1024; free=d["FreePhysicalMemory"]*1024
            used=total-free; pct=used/total*100
            lines.append(f"전체 {human(total)} 중 사용 중 {human(used)} ({pct:.0f}%), 남은 램 {human(free)}")
            if pct>=85: lines.append("⚠ 램이 거의 꽉 찼습니다. 버벅임의 가장 큰 원인일 수 있어요.")
            elif pct>=70: lines.append("램 사용량이 높은 편입니다. 크롬 탭·프로그램을 줄이면 빨라져요.")
        except Exception:
            lines.append("메모리 정보 확인 불가")
        top = ps("Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 10 | ForEach-Object { '{0} | {1} MB' -f $_.ProcessName, [math]::Round($_.WorkingSet64/1MB) }")
        if top:
            lines.append("램 많이 쓰는 프로그램 TOP 10:")
            lines.append(top)
    else:
        lines.append("윈도우에서만 확인 가능")
    return "\n".join(lines)

def diag_startup():
    lines=[section("시작 프로그램 (부팅할 때 자동으로 켜지는 것)")]
    if not IS_WIN:
        lines.append("윈도우에서만 확인 가능"); return "\n".join(lines)
    out = ps(r"Get-CimInstance Win32_StartupCommand | Select-Object Name,Location | ForEach-Object { $_.Name } | Sort-Object -Unique")
    if out:
        names=[n for n in out.splitlines() if n.strip()]
        lines.append(f"총 {len(names)}개:")
        lines += [f"- {n}" for n in names[:40]]
        lines.append("※ 끄기 후보: 메신저·업데이터·클라우드 동기화 중 안 쓰는 것. 이 프로그램은 자동으로 끄지 않습니다.")
        lines.append("끄는 방법: 작업 관리자(Ctrl+Shift+Esc) → 시작 앱 탭 → 안 쓰는 항목 우클릭 → 사용 안 함")
    else:
        lines.append("시작 프로그램 목록 확인 불가")
    return "\n".join(lines)

def diag_disk():
    lines=[section("디스크 여유 공간 · SSD 상태")]
    for drive in ([f"{c}:\\" for c in "CDEFG"] if IS_WIN else ["/"]):
        try:
            u=shutil.disk_usage(drive)
            pct=u.used/u.total*100
            lines.append(f"{drive} 전체 {human(u.total)} 중 여유 {human(u.free)} (사용 {pct:.0f}%)")
            if drive.startswith("C") and u.free < 15*1024**3:
                lines.append("⚠ C드라이브 여유가 15GB 미만입니다. 윈도우가 느려지고 업데이트가 실패할 수 있어요.")
        except Exception:
            pass
    if IS_WIN:
        health=ps("Get-PhysicalDisk -ErrorAction SilentlyContinue | ForEach-Object { \"$($_.FriendlyName) | 종류 $($_.MediaType) | 상태 $($_.HealthStatus)\" }")
        lines.append("저장장치 상태: " + (health or "확인 불가 (관리자 권한 필요할 수 있음)"))
        ext=ps("Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=2' | ForEach-Object { \"$($_.DeviceID) $($_.VolumeName) 여유 \" + [math]::Round($_.FreeSpace/1GB,1) + 'GB / 전체 ' + [math]::Round($_.Size/1GB,1) + 'GB' }")
        lines.append("외장하드/USB: " + (ext if ext else "연결된 외장 저장장치 없음"))
        lines.append("※ 외장하드에서 프로그램을 직접 실행하거나 동기화 폴더를 스캔하면 느려질 수 있어요.")
    return "\n".join(lines)

def diag_drivers():
    lines=[section("드라이버 문제 장치")]
    if not IS_WIN:
        lines.append("윈도우에서만 확인 가능"); return "\n".join(lines)
    out=ps("Get-CimInstance Win32_PNPEntity | Where-Object { $_.ConfigManagerErrorCode -ne 0 } | ForEach-Object { \"$($_.Name) (오류코드 $($_.ConfigManagerErrorCode))\" }")
    lines.append(out if out else "문제 있는 장치 없음 (정상)")
    return "\n".join(lines)

def temp_stats():
    total=0; count=0; cutoff=time.time()-86400
    roots=[Path(os.environ.get("TEMP","")), Path(os.environ.get("TMP",""))]
    seen=set()
    for root in roots:
        if not root or str(root) in seen or not root.exists(): continue
        seen.add(str(root))
        for p in root.rglob("*"):
            try:
                if p.is_file():
                    st=p.stat(); total+=st.st_size
                    if st.st_mtime<cutoff: count+=1
            except Exception: pass
    return total,count

def diag_temp():
    total,count=temp_stats()
    return "\n".join([section("임시 파일"),
        f"임시 폴더 용량: {human(total)} (하루 지난 파일 {count}개)",
        "아래 '임시 파일 정리' 버튼으로 하루 지난 임시 파일만 안전하게 지울 수 있어요."])

def advice(report):
    tips=[section("꼼꼼이의 한줄 진단")]
    if "램이 거의 꽉" in report: tips.append("1순위는 램 부족입니다. 크롬 탭을 줄이고, 안 쓰는 시작 프로그램을 꺼보세요.")
    if "C드라이브 여유가 15GB 미만" in report: tips.append("C드라이브 공간 확보가 급합니다. 임시 파일 정리부터 해보세요.")
    if "BugCheck" in report and "기록이 없" not in report: tips.append("블루스크린 코드가 리포트에 있으니, 이 리포트를 꼼꼼이에게 보내면 원인(드라이버/램/SSD)을 좁힐 수 있어요.")
    if len(tips)==1: tips.append("큰 이상 신호는 안 보입니다. 리포트를 꼼꼼이에게 보내면 더 자세히 봐줄게요.")
    tips.append("이 프로그램은 시스템 파일·레지스트리를 건드리지 않습니다.")
    return "\n".join(tips)

def run_diagnosis(progress=None):
    parts=[f"꼼꼼이 PC 진단 리포트 v{VERSION}\n만든 시각: {datetime.now():%Y-%m-%d %H:%M}"]
    steps=[("기본 정보",diag_system),("블루스크린 기록",diag_bluescreen),("메모리",diag_memory),
           ("시작 프로그램",diag_startup),("디스크·외장하드",diag_disk),("드라이버",diag_drivers),("임시 파일",diag_temp)]
    for name,fn in steps:
        if progress: progress(f"{name} 확인 중...")
        try: parts.append(fn())
        except Exception as e: parts.append(section(name)+f"\n확인 중 오류: {e}")
    report="\n".join(parts)
    return report+"\n"+advice(report)

def clean_temp():
    """하루 지난 사용자 임시 파일만 삭제. (삭제 개수, 확보 용량)"""
    cutoff=time.time()-86400; removed=0; freed=0
    roots={os.environ.get("TEMP",""), os.environ.get("TMP","")}
    for r in roots:
        if not r: continue
        root=Path(r)
        if not root.exists(): continue
        for p in list(root.rglob("*")):
            try:
                if p.is_file() and p.stat().st_mtime<cutoff:
                    size=p.stat().st_size; p.unlink(); removed+=1; freed+=size
            except Exception: pass
    return removed,freed

# ---------- GUI ----------
def main():
    import tkinter as tk
    from tkinter import messagebox, filedialog, scrolledtext
    root=tk.Tk(); root.title(f"꼼꼼이 PC 진단 v{VERSION}"); root.geometry("720x640")
    tk.Label(root,text="내 컴퓨터 진단",font=("Malgun Gothic",16,"bold")).pack(pady=(12,2))
    tk.Label(root,text="블루스크린·느림 원인을 찾아 쉬운 리포트로 만들어요. 시스템은 건드리지 않아요.",
             font=("Malgun Gothic",10)).pack()
    status=tk.Label(root,text="아래 버튼을 눌러주세요. 1분쯤 걸릴 수 있어요.",font=("Malgun Gothic",10),fg="#555")
    status.pack(pady=6)
    btns=tk.Frame(root); btns.pack(pady=4)
    text=scrolledtext.ScrolledText(root,font=("Malgun Gothic",10),wrap="word")
    text.pack(fill="both",expand=True,padx=12,pady=8)
    state={"report":""}

    def set_busy(busy,msg=""):
        for b in (b_diag,b_copy,b_save,b_clean):
            b.config(state="disabled" if busy else "normal")
        if msg: status.config(text=msg)

    def do_diag():
        set_busy(True,"진단 중...")
        def work():
            rep=run_diagnosis(lambda m: root.after(0,lambda: status.config(text=m)))
            def done():
                state["report"]=rep
                text.delete("1.0","end"); text.insert("1.0",rep)
                set_busy(False,"진단 완료! '리포트 복사'를 눌러 꼼꼼이에게 붙여넣어 보내주세요.")
            root.after(0,done)
        threading.Thread(target=work,daemon=True).start()

    def do_copy():
        if not state["report"]:
            messagebox.showinfo("먼저 진단","먼저 '진단 시작'을 눌러주세요."); return
        root.clipboard_clear(); root.clipboard_append(state["report"]); root.update()
        status.config(text="복사 완료! 채팅창에 붙여넣어 보내주세요.")

    def do_save():
        if not state["report"]:
            messagebox.showinfo("먼저 진단","먼저 '진단 시작'을 눌러주세요."); return
        path=filedialog.asksaveasfilename(defaultextension=".txt",
            initialfile=f"PC진단리포트-{datetime.now():%Y%m%d-%H%M}.txt",
            filetypes=[("텍스트 파일","*.txt")])
        if path:
            Path(path).write_text(state["report"],encoding="utf-8")
            status.config(text=f"저장 완료: {path}")

    def do_clean():
        total,count=temp_stats()
        if count==0:
            messagebox.showinfo("임시 파일 정리","지울 수 있는 하루 지난 임시 파일이 없어요."); return
        if not messagebox.askyesno("임시 파일 정리",
            f"하루 지난 임시 파일 {count}개(임시 폴더 전체 {human(total)})를 지울까요?\n"
            "문서·사진 같은 내 파일은 지우지 않습니다. 사용 중인 파일은 자동으로 건너뜁니다."):
            return
        set_busy(True,"임시 파일 정리 중...")
        def work():
            removed,freed=clean_temp()
            root.after(0,lambda:(set_busy(False,f"정리 완료: {removed}개 삭제, {human(freed)} 확보"),
                                 messagebox.showinfo("정리 완료",f"{removed}개를 지워 {human(freed)}를 확보했어요.")))
        threading.Thread(target=work,daemon=True).start()

    b_diag=tk.Button(btns,text="🔍 진단 시작",font=("Malgun Gothic",12,"bold"),width=16,command=do_diag)
    b_copy=tk.Button(btns,text="📋 리포트 복사",font=("Malgun Gothic",11),width=16,command=do_copy)
    b_save=tk.Button(btns,text="💾 파일로 저장",font=("Malgun Gothic",11),width=16,command=do_save)
    b_clean=tk.Button(btns,text="🧹 임시 파일 정리",font=("Malgun Gothic",11),width=18,command=do_clean)
    for b in (b_diag,b_copy,b_save,b_clean): b.pack(side="left",padx=4)
    root.mainloop()

if __name__=="__main__":
    if "--selftest" in sys.argv:
        print(run_diagnosis()); print("SELFTEST OK")
    else:
        main()
