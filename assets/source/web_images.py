# Makes the smaller pictures that the public website sends to phones and laptops.
# Run it again when a file in objects/ changes: python3 assets/source/web_images.py
import pathlib,re
import cv2
A=pathlib.Path(__file__).resolve().parents[1]
page=(A.parent/'console/templates/website.html').read_text()
(A/'web').mkdir(exist_ok=True)
for name in sorted(set(re.findall(r'/assets/objects/([\w]+)\.webp',page))):
    im=cv2.imread(str(A/f'objects/{name}.webp'),cv2.IMREAD_UNCHANGED);h,w=im.shape[:2]
    for size in (640,1280):
        if w<=size and size!=640: continue
        k=min(size,w);cv2.imwrite(str(A/f'web/{name}-{size}.webp'),cv2.resize(im,(k,round(h*k/w)),interpolation=cv2.INTER_AREA),[cv2.IMWRITE_WEBP_QUALITY,78])
