import base64, glob, io, os
from PIL import Image
files = sorted(f for f in glob.glob('shots/**/*', recursive=True) if f.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')))
frames = sorted(glob.glob('/mnt/vm/frames/*.png'))
if frames:
    files += [frames[len(frames) // 4], frames[-1]]
for f in files[:12]:
    out = io.BytesIO()
    Image.open(f).convert('RGB').save(out, 'JPEG', quality=80)
    d = base64.b64encode(out.getvalue()).decode()
    name = f.replace('/', '_').strip('_')
    for i in range(0, len(d), 4000):
        print(f'PIC {name} {i // 4000} {d[i:i + 4000]}')
