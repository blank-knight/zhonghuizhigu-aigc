import subprocess
ps = r"""
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap($b.Width, $b.Height)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
$bmp.Save('D:\zhonghuizhigu\desktop\win_shot.png')
"""
r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                   capture_output=True, text=True, timeout=30,
                   executable=r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
print(r.returncode, r.stdout[-200:], r.stderr[-200:] if r.stderr else "")
