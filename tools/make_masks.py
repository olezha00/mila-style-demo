"""Маски ткани для перекраски фото в браузере.

    python tools/make_masks.py content/images/photos/kurtki-uteplennye/model-1396/006666

Для каждого «N-ракурс.jpg» в папке создаёт «N-ракурс.mask.png»: белое — ткань,
которую можно перекрасить, чёрное — всё остальное. Ткань определяется по оттенку:
он должен быть близок к цвету из имени папки. Светоотражающая лента (оранжевая
и серая), фурнитура (тёмная, без цвета), кожа и фон в маску не попадают, потому что
их оттенок или насыщенность другие. Маску стоит просмотреть глазами и, если нужно,
поправить в любом графическом редакторе.
"""
import argparse
import colorsys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

HUE_TOLERANCE = 0.08   # ±29° по кругу оттенков
MIN_SATURATION = 0.25  # серое и белое — не ткань
MIN_VALUE = 0.06       # почти чёрное — тени, швы, кнопки
SHADOW_VALUE = 0.35    # в тени (темнее этого) ткань может быть менее насыщенной,
SHADOW_SATURATION = 0.12  # но не серой, как фурнитура и брюки
SHADOW_REACH = 7       # на сколько пикселей от ткани ищем её тени (нечётное)


def fabric_mask(photo, base_color):
    r, g, b = (int(base_color[i:i + 2], 16) / 255 for i in (0, 2, 4))
    base_hue = colorsys.rgb_to_hsv(r, g, b)[0]

    hsv = np.asarray(photo.convert("HSV"), dtype=np.float32) / 255
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    hue_distance = np.abs(hue - base_hue)
    hue_distance = np.minimum(hue_distance, 1 - hue_distance)  # оттенок — это круг
    same_hue = hue_distance < HUE_TOLERANCE
    fabric = same_hue & (sat > MIN_SATURATION) & (val > MIN_VALUE)
    # Складки и края силуэта в тени темнее и менее насыщенные, но оттенок у них тот же.
    # Без них по краю куртки остаётся тёмная кромка исходного цвета. Берём такие пиксели
    # только вплотную к ткани, чтобы не зацепить тёмные пятна в стороне (ботинки, брюки).
    shadow = same_hue & (sat > SHADOW_SATURATION) & (val < SHADOW_VALUE)
    near_fabric = Image.fromarray(fabric.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(SHADOW_REACH))
    fabric |= shadow & (np.asarray(near_fabric) > 0)

    mask = Image.fromarray(fabric.astype(np.uint8) * 255)
    # Убираем одиночные точки, затем закрываем мелкие дырки от шума JPEG и складок
    mask = mask.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    mask = mask.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))
    # Расширяем маску на пиксель, чтобы захватить переходные пиксели на краю ткани,
    # и делаем край мягким. Ореол на светлом фоне не появится: на краю маски site.js
    # не делает ткань светлее среднего (см. recolorToBlobUrl).
    mask = mask.filter(ImageFilter.MaxFilter(3))
    return mask.filter(ImageFilter.GaussianBlur(1.0))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path, help="папка с фото одного цвета, имя папки — цвет без #")
    args = parser.parse_args()
    base_color = args.folder.name
    if len(base_color) != 6 or any(c not in "0123456789abcdef" for c in base_color):
        parser.error("имя папки должно быть цветом вида 006666")
    for photo_path in sorted(args.folder.glob("*.jpg")):
        mask = fabric_mask(Image.open(photo_path).convert("RGB"), base_color)
        out = photo_path.with_suffix(".mask.png")
        mask.save(out, optimize=True)
        print(out)


if __name__ == "__main__":
    main()
