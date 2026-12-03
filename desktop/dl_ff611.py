import subprocess, os
# BtbN build (laggy-oss gh 备用: ffbinaries 6.1 不带 ffprobe; 用 BtbN win64 gpl)
urls = [
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
    "https://github.com/GyanD/codexffmpeg/releases/download/6.1.1/ffmpeg-6.1.1-essentials_build.zip",
]
dst = r"D:\zhonghuizhigu\desktop\ff611b.zip"
for url in urls:
    if os.path.exists(dst):
        os.remove(dst)
    r = subprocess.run(["cmd", "/c", f"curl -sL --max-time 600 -o {dst} {url}"],
                       capture_output=True, text=True, timeout=700,
                       executable=r"C:\Windows\System32\cmd.exe")
    sz = os.path.getsize(dst) if os.path.exists(dst) else -1
    print("try:", url.split("/")[3], "rc:", r.returncode, "size:", sz, flush=True)
    if sz > 50_000_000:
        print("GOT IT")
        break
