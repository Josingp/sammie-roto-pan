import os, sys, subprocess, platform, tomllib, shutil, shlex
import urllib.request

# ===== CONFIG =====
PYTHON_VERSION = "3.12"
REPO_URL = "https://github.com/Zarxrax/Sammie-Roto-2.git"
REPO_RAW_BASE = "https://raw.githubusercontent.com/Zarxrax/Sammie-Roto-2"
DEFAULT_BRANCH = "main"

def get_uv_exe():
    """Absolute path to the uv executable this installer bootstrapped with."""
    app_dir = os.path.abspath(os.path.dirname(__file__))
    exe_name = "uv.exe" if platform.system() == "Windows" else "uv"
    return os.path.join(app_dir, ".uv", exe_name)

def get_uv_env():
    """Environment for every uv subprocess manage.py invokes itself.
    Clears VIRTUAL_ENV so uv's internal build-isolation environment
    doesn't leak into child processes."""
    env = os.environ.copy()
    env.pop("VIRTUAL_ENV", None)
    return env

def fix_permissions():
    """Make launch scripts executable and clear download quarantine (macOS)."""
    if platform.system() == "Windows":
        return
    app_dir = os.path.abspath(os.path.dirname(__file__))

    for name in ("run_sammie.sh", "install.sh"):
        path = os.path.join(app_dir, name)
        if os.path.exists(path):
            try:
                os.chmod(path, os.stat(path).st_mode | 0o755)
            except OSError as e:
                print(f"[Warning: could not chmod {name}: {e}]")

    if platform.system() == "Darwin":
        # Skip the big generated folders; only the extracted download can be quarantined.
        skip = {".venv", ".uv", ".git"}
        for entry in os.listdir(app_dir):
            if entry in skip:
                continue
            subprocess.run(
                ["xattr", "-dr", "com.apple.quarantine", os.path.join(app_dir, entry)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
            )

def cleanup_cache():
    """After a successful install/reinstall/update, prunes the project cache."""
    run_command([get_uv_exe(), "cache", "prune"])

# ===== UTILS =====
def run_command(cmd):
    """Wrapper to handle uv commands."""
    print(">", " ".join(cmd))
    try:
        subprocess.check_call(cmd, env=get_uv_env())
    except subprocess.CalledProcessError as e:
        print(f"\nError executing command: {e}")
        sys.exit(1)
    except FileNotFoundError:
        print("\nError: 'uv' command not found. Please execute install.bat/install.sh")
        sys.exit(1)

def get_local_version():
    with open("pyproject.toml", "rb") as f:
        data = tomllib.load(f)
        return data["project"]["version"]

def get_remote_version(branch):
    raw_pyproject_url = f"{REPO_RAW_BASE}/{branch}/pyproject.toml"
    try:
        with urllib.request.urlopen(raw_pyproject_url) as response:
            data = tomllib.loads(response.read().decode())
            return data["project"]["version"]
    except Exception as e:
        print(f"[Warning: Could not check remote version: {e}]")
        return None

def parse_version(v):
    """Splits a dotted version string into a tuple of ints,
    e.g. '1.10.2' -> (1, 10, 2)."""
    parts = []
    for segment in v.strip().split("."):
        digits = ""
        for ch in segment:
            if not ch.isdigit():
                break
            digits += ch
        parts.append(int(digits) if digits else 0)
    return tuple(parts)

def is_newer_version(remote_v, local_v):
    """Returns True if remote_v is a newer release than local_v."""
    r, l = parse_version(remote_v), parse_version(local_v)
    length = max(len(r), len(l))
    r += (0,) * (length - len(r))
    l += (0,) * (length - len(l))
    return r > l

def get_installed_backend():
    """Detects which torch extra is currently installed (used for updates)."""
    if platform.system() == "Darwin":
        return "macos"

    if not os.path.exists(".venv"):
        return None

    try:
        result = subprocess.check_output(
            [get_uv_exe(), "pip", "show", "torch", "--python", ".venv"], 
            text=True, stderr=subprocess.DEVNULL, env=get_uv_env()
        )
        version_line = next((l for l in result.splitlines() if l.startswith("Version:")), "").lower()
        for backend in ["cu130", "cu126", "rocm", "xpu", "cpu"]:
            if backend in version_line:
                return backend
    except (subprocess.CalledProcessError, StopIteration):
        print("[Warning: Could not detect installed backend]")
        pass
    
    return None

# ===== GIT LOGIC =====
def init_git_tracking():
    """Initializes git tracking for the install (adds an 'origin' remote
    pointing at REPO_URL) without fetching or touching any local files.
    Safe to call any time — does nothing if .git already exists."""
    from dulwich.repo import Repo
    from dulwich import porcelain

    if os.path.exists(".git"):
        return

    print("[Initializing Git tracking...]")
    repo = Repo.init(".")
    porcelain.remote_add(repo, "origin", REPO_URL)

def pull_latest_code(branch):
    """Ensures the local files exactly match the given branch of the repository"""
    from dulwich import porcelain
    from dulwich.repo import Repo

    init_git_tracking()
    repo = Repo(".")

    print(f"[Fetching latest code from GitHub ({branch} branch)...]")
    porcelain.fetch(repo, "origin")

    print("[Restoring all program files to original state...]")
    porcelain.reset(repo, "hard", f"origin/{branch}")

    # The hard reset can rewrite files with their git-stored mode, so
    # re-apply the exec bit and clear quarantine.
    fix_permissions()

# ===== BACKEND SELECTION =====
BACKEND_OPTIONS = [
    ("cu130", "NVIDIA CUDA 13.0 (RTX, newer GPUs)"),
    ("cu126", "NVIDIA CUDA 12.6 (GTX, older GPUs)"),
    ("xpu",   "Intel Arc/Xe (XPU)"),
    ("rocm",  "AMD ROCm"),
    ("cpu",   "CPU (Slow)"),
]

def choose_backend():
    """Manually prompt the user for their hardware backend."""
    if platform.system() == "Darwin":
        return "macos"

    print("\nSelect PyTorch backend:")
    for i, (_, label) in enumerate(BACKEND_OPTIONS, 1):
        print(f"{i}) {label}")

    choice = input("> ").strip()
    try:
        return BACKEND_OPTIONS[int(choice) - 1][0]
    except (ValueError, IndexError):
        return "cpu"

def sync_env(backend, reinstall=False):
    """Uses uv sync to update or reinstall the environment."""
    cmd = [get_uv_exe(), "sync", "--frozen", "--python", PYTHON_VERSION, "--python-preference", "only-managed"]
    if backend:
        cmd.extend(["--extra", backend])
    
    if reinstall:
        print(f"\n[Reinstalling dependencies for {backend or 'Default/MPS'}...]")
        # --reinstall refreshes all;
        cmd.extend(["--reinstall"])
    else:
        print(f"\n[패키지 설치 중 ({backend or 'Default/MPS'}) — 처음엔 몇 분 걸립니다...]")

    run_command(cmd)

def create_shortcuts():
    """Creates/refreshes the appropriate desktop entry point for the current OS."""
    system = platform.system()
    if system == "Windows":
        create_windows_shortcut()
    elif system == "Darwin":
        create_mac_app()
    elif system == "Linux":
        create_linux_desktop_entry()

def resolve_backend(context="continue"):
    """Returns the currently installed backend, or prompts the user to pick
    one if it can't be detected (e.g. after a failed/partial install)."""
    backend = get_installed_backend()
    if not backend:
        if platform.system() != "Darwin":
            print(f"[Could not determine your previously installed backend — please reselect it to {context}.]")
        backend = choose_backend()
    return backend

def perform_update(branch):
    """Pulls the given branch, resyncs the environment, and refreshes
    shortcuts. Shared by both update paths in handle_update()."""
    pull_latest_code(branch)
    sync_env(resolve_backend())
    create_shortcuts()
    cleanup_cache()
    print("\nUpdate complete!")

# ===== CORE ACTIONS =====
def handle_update(branch):
    # Read the local version, with recovery if pyproject.toml is missing
    # or unreadable — a likely sign of a failed or partial install.
    try:
        local_v = get_local_version()
    except Exception as e:
        print(f"[Could not read local version: {e}]")
        print("[pyproject.toml may be missing or corrupt — this can happen after a failed install.]")
        recover = input("Pull latest code from GitHub to recover? (Y/n): ").strip().lower()
        if recover != "n":
            pull_latest_code(branch)
            sync_env(resolve_backend("continue recovery"))
            cleanup_cache()
            print("[Recovery complete!]")
        else:
            print("[No changes made. Consider using Reinstall/Repair from the main menu.]")
        return

    # Version numbers aren't a meaningful signal on a non-release branch --
    # always pull whatever's currently there instead of gating on them.
    if branch != DEFAULT_BRANCH:
        print(f"[Pulling latest '{branch}' branch...]")
        perform_update(branch)
        return

    remote_v = get_remote_version(branch)

    if remote_v is None:
        print("[Could not check for updates. Check your internet connection and try again.]")
        return

    if is_newer_version(remote_v, local_v):
        print(f"\nUpdate available: {remote_v} (current: {local_v})")
        if input("Install update now? (Y/n): ").strip().lower() == "n":
            print("Update skipped.")
            return
        perform_update(branch)
    else:
        print(f"[Already up to date (Version {local_v}).]")

def detect_backend():
    """PAN 빌드: GPU를 자동 감지해서 PyTorch 백엔드를 고른다 (질문 없음)."""
    if platform.system() == "Darwin":
        return "macos"
    forced = os.environ.get("PAN_BACKEND", "").strip().lower()
    if forced in ("cu130", "cu126", "cpu"):
        # 오프라인 패키지를 다른 PC용으로 만들 때: 이 PC의 GPU와 상관없이 지정한 백엔드로 설치
        print(f"[GPU 감지 생략] PAN_BACKEND={forced} 로 설치합니다.")
        return forced
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
            text=True, stderr=subprocess.DEVNULL, timeout=20)
        line = out.strip().splitlines()[0]
        name, driver, mem = [x.strip() for x in line.split(",")[:3]]
        major = int(driver.split(".")[0])
        backend = "cu130" if major >= 580 else "cu126"
        print(f"[GPU 감지] {name} / VRAM {mem} / 드라이버 {driver} -> {backend}")
        if major < 580:
            print("  (드라이버가 580 미만이라 CUDA 12.6으로 설치합니다. 최신 드라이버면 더 빠를 수 있습니다.)")
        return backend
    except Exception:
        pass
    print("[GPU 감지] NVIDIA GPU를 찾지 못했습니다 -> CPU 모드로 설치합니다.")
    print("  CPU 모드는 매우 느리고 VideoMaMa 매팅을 쓸 수 없습니다. NVIDIA GPU PC를 권장합니다.")
    return "cpu"


def download_models():
    print("\n[모델 다운로드] 전체 모델을 받습니다 (약 10GB, 인터넷 속도에 따라 수십 분).")
    print("  중간에 끊기면 install.bat을 다시 실행해서 '모델 다시 받기'를 고르세요. 받은 파일은 건너뜁니다.")
    run_command([get_uv_exe(), "run", "--no-sync", os.path.join("sammie", "model_downloader.py")])


def setup(branch=None, reinstall=False):
    """PAN 빌드 원클릭 설치: GPU 자동 감지 → 파이썬·패키지 → 바로가기 → 모델 전체 다운로드"""
    print("=" * 60)
    print(" Sammie-Roto PAN 전용 빌드 설치" + (" (재설치/복구)" if reinstall else ""))
    print("=" * 60)
    backend = detect_backend()

    fix_permissions()
    run_command([get_uv_exe(), "python", "install", "--no-bin", PYTHON_VERSION])
    sync_env(backend, reinstall=reinstall)
    create_shortcuts()
    cleanup_cache()
    download_models()

    print("\n설치 완료! 바탕화면의 'Sammie-Roto PAN' 아이콘이나 run_sammie.bat으로 실행하세요.")


# ===== CREATE SHORTCUTS =====
def create_mac_app():
    """Creates a double-clickable .app bundle on macOS."""

    app_dir = os.path.abspath(os.path.dirname(__file__))
    app_bundle = os.path.join(app_dir, "Sammie-Roto-2.app")
    macos_dir = os.path.join(app_bundle, "Contents", "MacOS")
    resources_dir = os.path.join(app_bundle, "Contents", "Resources")
    os.makedirs(macos_dir, exist_ok=True)
    os.makedirs(resources_dir, exist_ok=True)
    version = get_local_version()  # pulls from pyproject.toml

    src_icon = os.path.join(app_dir, "sammie", "resources", "icon.icns")
    dest_icon = os.path.join(resources_dir, "icon.icns")
    if os.path.exists(src_icon):
        shutil.copy(src_icon, dest_icon)

    # Launcher script
    launcher_path = os.path.join(macos_dir, "launcher")
    with open(launcher_path, "w") as f:
        f.write(
            '#!/usr/bin/env bash\n'
            f'cd {shlex.quote(app_dir)}\n'
            'exec /bin/bash ./run_sammie.sh\n'
        )
    os.chmod(launcher_path, os.stat(launcher_path).st_mode | 0o755)

    # Info.plist
    plist_path = os.path.join(app_bundle, "Contents", "Info.plist")
    with open(plist_path, "w") as f:
        f.write(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"'
            ' "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0">\n'
            '<dict>\n'
            '    <key>CFBundleName</key>\n'
            '    <string>Sammie-Roto-2</string>\n'
            '    <key>CFBundleIconFile</key>\n'
            '    <string>icon.icns</string>\n'
            '    <key>CFBundleExecutable</key>\n'
            '    <string>launcher</string>\n'
            '    <key>CFBundleIdentifier</key>\n'
            '    <string>com.zarxrax.sammie-roto-2</string>\n'
            '    <key>CFBundleVersion</key>\n'
            f'    <string>{version}</string>\n'
            '    <key>CFBundleShortVersionString</key>\n'
            f'    <string>{version}</string>\n'
            '    <key>CFBundlePackageType</key>\n'
            '    <string>APPL</string>\n'
            '</dict>\n'
            '</plist>\n'
        )

    # Clear quarantine flag so Gatekeeper doesn't block it
    try:
        subprocess.run(
            ["xattr", "-dr", "com.apple.quarantine", app_bundle],
            check=True, stderr=subprocess.DEVNULL
        )
    except subprocess.CalledProcessError:
        pass  # Not quarantined, nothing to clear

    print(f"Created {app_bundle}")

    # Create a symlink on the Desktop so the user has a convenient launch
    # point, mirroring the Windows/Linux shortcuts, without moving the
    # actual .app bundle (which must stay next to run_sammie.sh).
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if os.path.isdir(desktop):
        desktop_link = os.path.join(desktop, "Sammie-Roto-2.app")
        try:
            if os.path.islink(desktop_link) or os.path.exists(desktop_link):
                os.remove(desktop_link)
            os.symlink(app_bundle, desktop_link)
            print(f"Created Desktop shortcut at: {desktop_link}")
        except OSError as e:
            print(f"[Warning: Could not create Desktop shortcut: {e}]")

    # Also symlink into ~/Applications so Spotlight/Launchpad can find and
    # launch it like a normal installed app.
    user_apps = os.path.join(os.path.expanduser("~"), "Applications")
    try:
        os.makedirs(user_apps, exist_ok=True)
        apps_link = os.path.join(user_apps, "Sammie-Roto-2.app")
        if os.path.islink(apps_link) or os.path.exists(apps_link):
            os.remove(apps_link)
        os.symlink(app_bundle, apps_link)
        print(f"Added to your Applications folder: {apps_link}")
    except OSError as e:
        print(f"[Warning: Could not add to ~/Applications: {e}]")

    print("Double-click the Desktop icon to launch, or find it via Spotlight!")


def create_linux_desktop_entry():
    """Creates a .desktop file for GNOME and KDE integration."""
    home = os.path.expanduser("~")
    apps_dir = os.path.join(home, ".local", "share", "applications")
    os.makedirs(apps_dir, exist_ok=True)
    
    desktop_path = os.path.join(apps_dir, "sammie-roto-2.desktop")
    app_dir = os.path.abspath(os.path.dirname(__file__))
    icon_path = os.path.join(app_dir, "sammie", "resources", "icon.png")
    run_sh_path = os.path.join(app_dir, "run_sammie.sh")

    content = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=Sammie-Roto-2",
        "Comment=Video Rotoscoping and Masking Tool",
        f"Exec=\"{run_sh_path}\"",
        f"Icon={icon_path}",
        "Terminal=false",
        "Categories=Graphics;Video;VideoEditing;",
        "StartupWMClass=Sammie-Roto-2",
    ]

    with open(desktop_path, "w") as f:
        f.write("\n".join(content))
    
    os.chmod(desktop_path, 0o755)
    print(f"Created Linux desktop shortcut at: {desktop_path}")

def create_windows_shortcut():
    """바탕화면 바로가기 (OneDrive로 옮겨진 바탕화면도 지원)"""
    app_dir = os.path.abspath(os.path.dirname(__file__))
    target = os.path.join(app_dir, "run_sammie.bat")
    icon = os.path.join(app_dir, "sammie", "resources", "icon.ico")
    q = lambda x: x.replace("'", "''")
    target, app_dir, icon = q(target), q(app_dir), q(icon)

    ps_script = (
        "$d = [Environment]::GetFolderPath('Desktop');"
        "$ws = New-Object -ComObject WScript.Shell;"
        "$s = $ws.CreateShortcut((Join-Path $d 'Sammie-Roto PAN.lnk'));"
        f"$s.TargetPath = '{target}';"
        f"$s.WorkingDirectory = '{app_dir}';"
        f"$s.IconLocation = '{icon}';"
        "$s.Save()"
    )

    try:
        subprocess.check_call(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        print("바탕화면에 'Sammie-Roto PAN' 바로가기를 만들었습니다.")
    except subprocess.CalledProcessError as e:
        print(f"[경고] 바탕화면 바로가기를 만들지 못했습니다: {e} — run_sammie.bat으로 실행하세요.")

# ===== ENTRY =====
def is_app_running():
    """Checks whether Sammie-Roto is currently running by reading the PID
    from Qt's lock file and verifying the process is actually alive."""
    lock_path = os.path.join(
        os.environ.get("TEMP", os.environ.get("TMP", "")) if platform.system() == "Windows" else "/tmp",
        "sammie-roto.lock"
    )
    if not os.path.exists(lock_path):
        return False
    try:
        with open(lock_path, "r") as f:
            pid = int(f.readline().strip())
    except (ValueError, OSError):
        return False  # Unreadable or malformed — treat as stale

    if platform.system() == "Windows":
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True, text=True
        )
        return str(pid) in result.stdout
    else:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False  # Process doesn't exist — stale lock
        except PermissionError:
            return True   # Process exists but we can't signal it — assume running

def main():
    # 설치 안 됨 → 바로 설치
    if not os.path.exists(".venv"):
        setup()
        return

    if os.environ.get("PAN_AUTO", "").strip().lower() == "reinstall":
        # 오프라인 패키지 만들기: 메뉴 없이 재설치/복구 (패키지 + 빠진 모델)
        setup(reinstall=True)
        return

    if is_app_running():
        print("\n[경고] Sammie-Roto가 실행 중입니다. 먼저 종료한 뒤 다시 실행하세요.")
        if input("그래도 계속할까요? (y/N): ").strip().lower() != "y":
            sys.exit(0)

    print("\nSammie-Roto PAN 관리")
    print("1) 재설치/복구")
    print("2) 모델 다시 받기 (빠진 것만)")
    print("3) 종료")
    choice = input("> ").strip()
    if choice == "1":
        setup(reinstall=True)
    elif choice == "2":
        download_models()
    else:
        sys.exit(0)

if __name__ == "__main__":
    main()